import tempfile
import threading
from pathlib import Path

from audio.player import AudioPlayer
from audio.recorder import AudioRecorder
from config import Settings
from memory import (
    ConversationMemory,
    IntentRouter,
    NotesStore,
    note_from_route,
    wants_save_fallback,
)
from minimax.chat import MiniMaxChat
from minimax.client import MiniMaxClient
from stt import create_stt
from tts import create_tts
from pebble_time.alert import play_alarm_alert
from pebble_time.alarms import Alarm, AlarmStore, alarm_from_route
from pebble_time.clock import LocalClock
from pebble_time.scheduler import AlarmScheduler
from triggers.base import RecordTrigger


class VoiceAssistant:
    def __init__(
        self,
        settings: Settings,
        trigger: RecordTrigger,
    ) -> None:
        self.settings = settings
        self.trigger = trigger

        client = MiniMaxClient(settings)
        memory_dir = Path(settings.memory_dir)
        self.memory = ConversationMemory(
            base_dir=memory_dir,
            max_context_chars=settings.memory_max_chars,
            max_turns_in_prompt=settings.memory_max_turns,
        )
        self.clock = LocalClock(timezone=settings.timezone)
        self.notes = NotesStore(base_dir=memory_dir)
        self.alarms = AlarmStore(base_dir=memory_dir, clock=self.clock)
        self.router = IntentRouter(client, settings)
        self.recorder = AudioRecorder(sample_rate=settings.sample_rate)
        self.player = AudioPlayer()
        self.stt = create_stt(settings, client)
        self.chat = MiniMaxChat(client, settings, memory=self.memory)
        self.tts = create_tts(settings, client)
        self.alarm_scheduler = AlarmScheduler(
            self.alarms,
            on_fire=self._on_alarm_fire,
            poll_interval=settings.alarm_poll_seconds,
        )

    def run_once(self) -> bool:
        """Run one listen-think-speak cycle. Returns False when user quits."""
        self.trigger.wait_for_start()
        self.recorder.start()
        self.trigger.wait_for_stop()

        audio = self.recorder.stop()
        with tempfile.TemporaryDirectory() as tmp_dir:
            wav_path = self.recorder.save_wav(audio, Path(tmp_dir) / "input.wav")
            transcript = self.stt.transcribe_file(wav_path)

        if not transcript.strip():
            print("No speech detected. Try again.")
            return True

        print(f"You said: {transcript}")

        if transcript.strip().lower() in {"quit", "exit", "goodbye", "stop"}:
            print("Goodbye.")
            return False

        try:
            extra_context = self._build_turn_context(transcript)
            reply = self.chat.ask(transcript, extra_context=extra_context)
        except Exception as exc:
            raise RuntimeError(
                f"Thinking failed (MiniMax chat API): {exc}\n"
                "  Your speech was transcribed locally — this is not an STT problem."
            ) from exc

        print(f"Assistant: {reply}")

        print("Speaking...")
        try:
            audio_bytes = self.tts.synthesize(reply)
        except Exception as exc:
            raise RuntimeError(f"Speaking failed (TTS): {exc}") from exc

        self.player.play_mp3_bytes(audio_bytes)
        return True

    def _build_turn_context(self, transcript: str) -> str:
        """Clock, alarms, notes — injected every turn."""
        context_parts: list[str] = [
            self.clock.format_for_prompt(),
            self.alarms.next_alarm_snippet(),
        ]
        recent = self.memory.get_recent_chat_messages(limit=8)
        clock_line = self.clock.format_for_router()
        route = self.router.route(
            transcript,
            recent_messages=recent,
            clock_line=clock_line,
        )
        print(f"  [route] intent={route.intent}")

        if route.intent == "save_note":
            payload = note_from_route(route.note)
            if not payload and wants_save_fallback(transcript, route):
                print("  [notes] extracting note from conversation context…")
                payload = note_from_route(
                    self.router.extract_note(transcript, recent_messages=recent)
                )
            if payload:
                saved = self.notes.save(**payload)
                print(f'  [notes] saved: {saved.note_type} — "{saved.title}"')
                context_parts.append(_just_saved_message(saved))
            else:
                print("  [notes] save failed — could not build note content")
                context_parts.append(
                    "System: Could NOT save a note (missing details). "
                    "Ask the user what to save, or use the recent conversation."
                )

        elif route.intent == "complete_task":
            query = (route.task_query or transcript).strip()
            removed = self.notes.complete_task(query, recent_messages=recent)
            if removed:
                print(f'  [notes] finished & removed task: "{removed.title}"')
                context_parts.append(
                    f'System: JUST NOW removed completed task "{removed.title}" '
                    f"(you finished it). Tell the user it is done and removed."
                )
            else:
                print("  [notes] finish task failed — no matching open task")
                context_parts.append(
                    "System: Could NOT find an open task to finish. "
                    "Ask which task they mean."
                )

        elif route.intent == "delete_note":
            query = (route.delete_query or transcript).strip()
            deleted = self.notes.delete_task(query, recent_messages=recent)
            if not deleted:
                deleted_notes = self.notes.delete_matching(query, limit=1)
                deleted = deleted_notes[0] if deleted_notes else None
            if deleted:
                print(f'  [notes] deleted: "{deleted.title}"')
                context_parts.append(
                    f'System: Deleted "{deleted.title}" from notes. Confirm to the user.'
                )
            else:
                print("  [notes] delete failed — no match")
                context_parts.append(
                    "System: No matching note or task was found to delete. "
                    "Ask what to remove."
                )

        elif route.intent == "list_tasks":
            tasks = self.notes.list_open_tasks()
            print(f"  [notes] listing {len(tasks)} open task(s)")
            context_parts.append(self.notes.format_open_tasks_list(tasks))

        elif route.intent == "search_notes":
            query = (route.search_query or transcript).strip()
            found = self.notes.search(query)
            context_parts.append(self.notes.format_for_prompt(found))
            chat_hits = self.memory.search_chat(query, limit=5)
            if chat_hits:
                context_parts.append(self.memory.format_chat_search_for_prompt(chat_hits))
            if not found and "task" in transcript.lower():
                context_parts.append(self.notes.format_open_tasks_list())

        elif route.intent == "metric_query":
            metric = (route.metric_name or "running").strip()
            facts = self.notes.list_facts_with_metric(metric)
            context_parts.append(self.notes.format_for_prompt(facts))
            if not facts:
                context_parts.append(
                    f"System: No tracked data found for metric '{metric}' yet."
                )

        elif route.intent == "set_alarm":
            parsed = alarm_from_route(route.alarm, self.clock)
            if not parsed:
                parsed = alarm_from_route(
                    self.router.extract_alarm(
                        transcript,
                        recent_messages=recent,
                        clock_line=clock_line,
                    ),
                    self.clock,
                )
            if parsed:
                fire_at, label = parsed
                try:
                    saved = self.alarms.schedule(fire_at, label)
                    print(f'  [alarm] scheduled: "{saved.label}" at {saved.fire_at}')
                    context_parts.append(
                        f'System: JUST NOW set alarm "{saved.label}" for '
                        f"{saved.fire_at}. Confirm the time clearly."
                    )
                except ValueError as exc:
                    print(f"  [alarm] schedule failed: {exc}")
                    context_parts.append(
                        f"System: Could NOT set alarm — {exc}. Ask for a future time."
                    )
            else:
                context_parts.append(
                    "System: Could NOT parse alarm time. Ask when to ring."
                )

        elif route.intent == "list_alarms":
            scheduled = self.alarms.list_scheduled()
            print(f"  [alarm] listing {len(scheduled)} alarm(s)")
            context_parts.append(self.alarms.format_for_prompt(scheduled))

        elif route.intent == "cancel_alarm":
            query = (route.cancel_alarm_query or transcript).strip()
            cancelled = self.alarms.cancel_matching(query)
            if cancelled:
                titles = ", ".join(a.label for a in cancelled)
                print(f"  [alarm] cancelled: {titles}")
                context_parts.append(
                    f"System: Cancelled alarm(s): {titles}. Confirm to the user."
                )
            else:
                context_parts.append(
                    "System: No matching scheduled alarm to cancel."
                )

        elif route.intent == "chat":
            implicit = note_from_route(route.implicit_note)
            if not implicit:
                implicit = _implicit_note_heuristic(transcript)
            if implicit:
                saved = self.notes.save(**implicit)
                print(f'  [notes] auto-saved: {saved.note_type} — "{saved.title}"')
                context_parts.append(_just_saved_message(saved))

        _attach_open_tasks_if_relevant(transcript, route, context_parts, self.notes)
        return "\n\n".join(context_parts)

    def _on_alarm_fire(self, alarm: Alarm) -> None:
        play_alarm_alert(alarm)

        def speak() -> None:
            try:
                audio = self.tts.synthesize(f"Alarm. {alarm.label}.")
                self.player.play_mp3_bytes(audio)
            except Exception as exc:
                print(f"[alarm] TTS failed: {exc}")

        threading.Thread(target=speak, name="alarm-tts", daemon=True).start()

    def run_loop(self) -> None:
        print("Voice assistant ready.")
        print(f"Memory database: {self.memory.base_dir / 'pebble.db'}")
        print(f"Local time: {self.clock.now().strftime('%A %Y-%m-%d %H:%M')}")
        self.alarm_scheduler.start()
        print("Alarm scheduler running (checks every "
              f"{self.settings.alarm_poll_seconds:g}s).")
        print("Press Ctrl+C to quit.\n")

        try:
            while True:
                try:
                    if not self.run_once():
                        break
                    print()
                except KeyboardInterrupt:
                    print("\nGoodbye.")
                    break
                except Exception as exc:
                    print(f"Error: {exc}")
                    if "2056" in str(exc) or "usage limit" in str(exc).lower():
                        print(
                            "\n  This is a MiniMax account/quota limit, not a bug in the app.\n"
                            "  • Listening (Whisper) runs on your PC — that part worked.\n"
                            "  • Only chat/thinking needs MiniMax credits (TTS can be free — see TTS_PROVIDER=edge).\n"
                            "  • If your key is a Token Plan key (for Cursor/IDE), create a\n"
                            "    pay-as-you-go API key instead:\n"
                            "    https://platform.minimax.io/user-center/basic-information/interface-key\n"
                            "  • Add balance under Billing → Balance, or wait for the limit reset.\n"
                        )
                    print("Try again.\n")
        finally:
            self.alarm_scheduler.stop()


def _just_saved_message(saved) -> str:
    return (
        f'System: JUST NOW saved (this turn only) a {saved.note_type} note: '
        f'"{saved.title}". Tell the user you saved it just now. '
        f"Do NOT say it was saved earlier, already saved, or already in memory."
    )


def _attach_open_tasks_if_relevant(
    transcript: str,
    route,
    context_parts: list[str],
    notes: NotesStore,
) -> None:
    """Inject live task list when user asks about tasks but router picked chat/search."""
    if route.intent == "list_tasks":
        return
    if "OPEN TASKS" in "\n\n".join(context_parts):
        return
    lower = transcript.lower()
    task_words = ("task", "todo", "to-do", "to do", "check that", "still open")
    if not any(w in lower for w in task_words):
        return
    if route.intent not in ("chat", "search_notes"):
        return
    tasks = notes.list_open_tasks()
    print(f"  [notes] attaching {len(tasks)} open task(s) (router was {route.intent})")
    context_parts.append(notes.format_open_tasks_list(tasks))


def _implicit_note_heuristic(transcript: str) -> dict[str, str | list[str] | None] | None:
    """Save obvious events/tasks without waiting for the router."""
    text = transcript.strip()
    lower = text.lower()
    if len(text) < 12:
        return None
    if any(
        h in lower
        for h in ("save", "remember", "did you", "forget", "delete", "done", "finished")
    ):
        return None

    event_words = (
        "presentation",
        "meeting",
        "appointment",
        "interview",
        "exam",
        "deadline",
        "tomorrow",
        "today at",
    )
    if any(w in lower for w in event_words):
        return {
            "note_type": "event",
            "title": text[:60],
            "body": text,
            "summary": text[:120],
            "tags": ["auto"],
            "status": "active",
            "event_at": None,
            "metadata": {},
        }
    return None
