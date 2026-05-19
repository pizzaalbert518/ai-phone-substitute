"""Route voice input to chat, note save, search, tasks, delete, or metrics."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from config import Settings
from minimax.client import MiniMaxClient

ROUTER_PROMPT = """You classify what the user wants from a voice-only pocket assistant.

Return ONLY valid JSON (no markdown) with this shape:
{
  "intent": "chat" | "save_note" | "search_notes" | "list_tasks" | "complete_task" | "delete_note" | "metric_query" | "set_alarm" | "list_alarms" | "cancel_alarm",
  "note": null or {
    "note_type": "task" | "idea" | "fact" | "event",
    "title": "short label",
    "body": "full content to store",
    "summary": "one line",
    "tags": ["tag1"],
    "status": "active",
    "event_at": null or ISO-8601 datetime,
    "metadata": {}
  },
  "search_query": null or "words to find notes",
  "delete_query": null or "what to forget",
  "task_query": null or "which task (e.g. buy milk)",
  "metric_name": null or "e.g. running_distance_km",
  "implicit_note": null or same shape as "note",
  "alarm": null or {
    "fire_at": "ISO-8601 local datetime (must be after NOW)",
    "label": "short label"
  },
  "cancel_alarm_query": null or "which alarm to cancel"
}

CURRENT TIME is in the user message — use it for alarm times.

Rules:
- save_note: user wants to remember something NOW — including "save it", "remember that",
  or stating an event/task/fact to keep. ALWAYS fill "note" with title, body, note_type.
- When the user says "save it" / "just save" / "remember that" with no details, use
  RECENT CONVERSATION below to build the note body (e.g. their presentation tomorrow).
- implicit_note: during normal chat, something worth storing (task, idea, fact, event).
  Use for presentations, appointments, todos, personal facts, ideas, metrics
  (metadata.metrics as [{"name": "running_distance_km", "value": 5.2, "unit": "km"}]).
- search_notes: asking what they saved, whether something was saved, or "did you save it".
- list_tasks: asking todos / what to do / what is still open / "check my tasks".
- complete_task: user finished a todo (done, finished, completed, checked off) — removes it.
  Same words as save: "I'm done with X", "already did that", "finished the test".
- delete_note: explicit delete/remove/forget/clear (user says delete, not only done).
- save_note: remember, save, keep track, jot down, log, don't forget, store, note, etc.
- metric_query: evolution/trend of a tracked number.
- set_alarm: wake me, set alarm, remind me at X — fill "alarm" with fire_at and label.
- list_alarms: what alarms are set / upcoming alarms.
- cancel_alarm: cancel/delete/stop an alarm.
- chat: general talk with nothing to store (including "what time is it" if only asking).

For presentations/meetings use note_type "event" and event_at when time is known.
"845" or "8:45" means 08:45. Combine fact + journal + log into note_type "fact".
"""

NOTE_EXTRACTOR_PROMPT = """Extract a single note to save from the user's request and recent conversation.
Return ONLY valid JSON:
{
  "note_type": "task" | "idea" | "fact" | "event",
  "title": "short label",
  "body": "full content",
  "summary": "one line",
  "tags": [],
  "status": "active",
  "event_at": null or ISO-8601 datetime,
  "metadata": {}
}
The body must not be empty. Use conversation context when the user only says "save it"."""

ALARM_EXTRACTOR_PROMPT = """Extract one alarm from the user request.
CURRENT TIME is in the user message. Return ONLY valid JSON:
{
  "fire_at": "ISO-8601 local datetime, must be after NOW",
  "label": "short label"
}
Examples: "alarm at 7 tomorrow" -> tomorrow 07:00, "wake me in 30 minutes" -> NOW+30min."""

SET_ALARM_HINTS = (
    "set an alarm",
    "set alarm",
    "wake me",
    "wake me up",
    "alarm for",
    "alarm at",
    "remind me at",
    "remind me in",
)

LIST_ALARM_HINTS = (
    "list alarms",
    "my alarms",
    "what alarms",
    "any alarms",
    "upcoming alarm",
)

CANCEL_ALARM_HINTS = (
    "cancel alarm",
    "cancel the alarm",
    "stop alarm",
    "delete alarm",
    "turn off alarm",
)

SAVE_HINTS = (
    "save",
    "remember",
    "note that",
    "write down",
    "don't forget",
    "dont forget",
    "just save",
    "store this",
    "keep this",
    "keep track",
    "keep in mind",
    "make a note",
    "take a note",
    "jot down",
    "log this",
    "log that",
    "hold onto",
    "track that",
    "track this",
    "record this",
    "record that",
    "put down",
    "note down",
    "memorize",
    "memorise",
)

SEARCH_HINTS = (
    "did you save",
    "have you saved",
    "is it saved",
    "is it deleted",
    "was it deleted",
    "what did i note",
    "what did i save",
    "show my notes",
    "read it back",
    "find my note",
)

LIST_TASK_HINTS = (
    "what tasks",
    "which tasks",
    "open tasks",
    "still open",
    "my tasks",
    "to-do",
    "todo list",
    "task list",
    "any tasks",
)

COMPLETE_TASK_HINTS = (
    "check off",
    "check it off",
    "mark as done",
    "mark done",
    "mark it done",
    "completed",
    "i've done",
    "ive done",
    "i have done",
    "already done",
    "already did",
    "finished",
    "finished that",
    "finished the",
    "done with",
    "done that",
    "done the",
    "got it done",
    "did that",
    "have done",
    "all done",
    "i'm done",
    "im done",
    "task is done",
    "task's done",
)

DELETE_TASK_HINTS = (
    "delete the task",
    "delete task",
    "remove the task",
    "remove task",
    "delete that task",
    "get rid of",
    "clear the task",
)

EXPLICIT_DELETE_WORDS = ("delete", "remove", "forget", "get rid", "clear")


@dataclass
class RouteResult:
    intent: str
    note: dict[str, Any] | None = None
    implicit_note: dict[str, Any] | None = None
    search_query: str | None = None
    delete_query: str | None = None
    task_query: str | None = None
    metric_name: str | None = None
    alarm: dict[str, Any] | None = None
    cancel_alarm_query: str | None = None


class IntentRouter:
    def __init__(self, client: MiniMaxClient, settings: Settings) -> None:
        self.client = client
        self.settings = settings

    def route(
        self,
        user_text: str,
        *,
        recent_messages: list[dict[str, str]] | None = None,
        clock_line: str = "",
    ) -> RouteResult:
        user_block = _format_user_block(user_text, recent_messages, clock_line)
        payload = self._chat(
            [
                {"role": "system", "content": ROUTER_PROMPT},
                {"role": "user", "content": user_block},
            ],
            temperature=0.2,
        )
        raw = _extract_content(payload)
        data = _parse_json_object(raw)
        result = RouteResult(
            intent=data.get("intent", "chat"),
            note=data.get("note"),
            implicit_note=data.get("implicit_note"),
            search_query=data.get("search_query"),
            delete_query=data.get("delete_query"),
            task_query=data.get("task_query"),
            metric_name=data.get("metric_name"),
            alarm=data.get("alarm"),
            cancel_alarm_query=data.get("cancel_alarm_query"),
        )
        result = _apply_heuristics(user_text, result, recent_messages)
        return result

    def extract_alarm(
        self,
        user_text: str,
        *,
        recent_messages: list[dict[str, str]] | None = None,
        clock_line: str = "",
    ) -> dict[str, Any] | None:
        user_block = _format_user_block(user_text, recent_messages, clock_line)
        payload = self._chat(
            [
                {"role": "system", "content": ALARM_EXTRACTOR_PROMPT},
                {"role": "user", "content": user_block},
            ],
            temperature=0.2,
        )
        raw = _extract_content(payload)
        data = _parse_json_object(raw)
        if data.get("fire_at") and data.get("label"):
            return data
        return None

    def extract_note(
        self,
        user_text: str,
        *,
        recent_messages: list[dict[str, str]] | None = None,
    ) -> dict[str, Any] | None:
        """Fallback: build note JSON from utterance + recent chat."""
        user_block = _format_user_block(user_text, recent_messages)
        payload = self._chat(
            [
                {"role": "system", "content": NOTE_EXTRACTOR_PROMPT},
                {"role": "user", "content": user_block},
            ],
            temperature=0.2,
        )
        raw = _extract_content(payload)
        data = _parse_json_object(raw)
        if data.get("body"):
            return data
        return None

    def _chat(self, messages: list[dict[str, str]], *, temperature: float) -> dict[str, Any]:
        return self.client.post_json(
            "/v1/chat/completions",
            {
                "model": self.settings.chat_model,
                "messages": messages,
                "temperature": temperature,
                "max_completion_tokens": 512,
            },
        )


def _format_user_block(
    user_text: str,
    recent_messages: list[dict[str, str]] | None,
    clock_line: str = "",
) -> str:
    parts = []
    if clock_line:
        parts.append(clock_line)
        parts.append("")
    if recent_messages:
        lines = ["RECENT CONVERSATION (newest last):"]
        for msg in recent_messages[-8:]:
            role = msg.get("role", "user")
            label = "User" if role == "user" else "Assistant"
            lines.append(f"{label}: {msg.get('content', '')}")
        lines.append("")
        parts.append("\n".join(lines))
    parts.append(f"CURRENT USER MESSAGE:\n{user_text.strip()}")
    return "\n".join(parts)


def _apply_heuristics(
    user_text: str,
    result: RouteResult,
    recent_messages: list[dict[str, str]] | None = None,
) -> RouteResult:
    lower = user_text.lower()
    explicit_delete = _is_explicit_delete(lower)

    if any(h in lower for h in CANCEL_ALARM_HINTS) or (
        "cancel" in lower and "alarm" in lower
    ):
        result.intent = "cancel_alarm"
        if not result.cancel_alarm_query:
            result.cancel_alarm_query = user_text
    elif any(h in lower for h in SET_ALARM_HINTS):
        result.intent = "set_alarm"
    elif any(h in lower for h in LIST_ALARM_HINTS):
        result.intent = "list_alarms"

    if explicit_delete or any(h in lower for h in DELETE_TASK_HINTS) or (
        "delete" in lower and "task" in lower
    ):
        result.intent = "delete_note"
        if not result.delete_query:
            result.delete_query = user_text
    elif _is_task_finished(lower):
        result.intent = "complete_task"
        if not result.task_query:
            result.task_query = user_text

    if any(h in lower for h in LIST_TASK_HINTS):
        result.intent = "list_tasks"

    if "check" in lower and _recent_mentions_tasks(recent_messages):
        if result.intent == "chat":
            result.intent = "list_tasks"

    if ("deleted" in lower or "gone" in lower) and _recent_mentions_tasks(
        recent_messages
    ):
        if result.intent in ("chat", "search_notes"):
            result.intent = "list_tasks"

    if any(h in lower for h in SEARCH_HINTS):
        if result.intent == "chat":
            result.intent = "search_notes"
        if not result.search_query:
            result.search_query = user_text

    if any(h in lower for h in SAVE_HINTS):
        if result.intent == "chat":
            result.intent = "save_note"
        if result.intent == "save_note" and not _has_note_body(result.note):
            pass  # caller will run extract_note fallback

    return result


def _is_explicit_delete(lower: str) -> bool:
    if "don't forget" in lower or "dont forget" in lower:
        return False
    return any(w in lower for w in EXPLICIT_DELETE_WORDS)


def _is_task_finished(lower: str) -> bool:
    if any(h in lower for h in COMPLETE_TASK_HINTS):
        return True
    if lower.strip() in ("done", "finished", "completed"):
        return True
    padded = f" {lower} "
    return " done " in padded or lower.rstrip().endswith(" done")


def _recent_mentions_tasks(recent_messages: list[dict[str, str]] | None) -> bool:
    if not recent_messages:
        return False
    blob = " ".join(m.get("content", "") for m in recent_messages[-6:]).lower()
    return "task" in blob or "buy milk" in blob or "open task" in blob


def _has_note_body(note: dict[str, Any] | None) -> bool:
    return bool(note and isinstance(note, dict) and (note.get("body") or "").strip())


def _extract_content(payload: dict[str, Any]) -> str:
    try:
        return str(payload["choices"][0]["message"]["content"]).strip()
    except (KeyError, IndexError, TypeError):
        return "{}"


def _parse_json_object(text: str) -> dict[str, Any]:
    text = re.sub(r"```(?:json)?\s*", "", text).strip().rstrip("`")
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        text = text[start : end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"intent": "chat"}


def note_from_route(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if not data or not isinstance(data, dict):
        return None
    body = (data.get("body") or "").strip()
    if not body:
        return None
    note_type = data.get("note_type", "fact")
    if note_type not in ("task", "idea", "fact", "event"):
        note_type = "fact"
    return {
        "note_type": note_type,
        "title": (data.get("title") or body[:60]).strip(),
        "body": body,
        "summary": (data.get("summary") or body[:120]).strip(),
        "tags": data.get("tags") if isinstance(data.get("tags"), list) else [],
        "status": data.get("status", "active"),
        "event_at": data.get("event_at"),
        "metadata": data.get("metadata")
        if isinstance(data.get("metadata"), dict)
        else {},
    }


def wants_save_fallback(user_text: str, route: RouteResult) -> bool:
    lower = user_text.lower()
    if route.intent == "save_note" and not _has_note_body(route.note):
        return True
    if any(h in lower for h in SAVE_HINTS) and not _has_note_body(route.note):
        return True
    return False
