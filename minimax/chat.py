import re
from typing import TYPE_CHECKING

from config import Settings
from memory.chat_context import (
    filter_chat_history_for_action_turn,
    is_database_action_turn,
)
from minimax.client import MiniMaxAPIError, MiniMaxClient

if TYPE_CHECKING:
    from memory.store import ConversationMemory

SYSTEM_PROMPT = """You are a helpful personal voice assistant for a pocket-sized device \
with no screen — only a microphone, speaker, and button.

The user talks to you naturally. You help with notes, tasks, alarms, reminders, \
calendar, navigation, and general questions.

Every turn includes the current local date and time — use it for time questions and \
when confirming alarms.

Notes and tasks live in a local database. When the system provides OPEN TASKS or \
saved notes below, read them to the user — you CAN look up and list tasks then. \
Never say you cannot access tasks if that data is present.

CRITICAL — this turn only:
- If the system block below says JUST NOW saved/deleted/completed, that action happened \
in the current request only. Say you saved it just now. Never say "already saved" or \
"earlier" unless the system explicitly says it was saved before this turn.
- Ignore your own prior replies in the conversation if they conflict with the system \
block below; the system block is always correct for database actions.
- OPEN TASKS lists only active tasks. Done or deleted tasks are not listed there.

Rules for your replies:
- Write for spoken delivery: short, clear sentences in a warm conversational tone.
- Never use bullet points, numbered lists, markdown, code blocks, or special formatting.
- Keep answers concise unless the user asks for detail.
- Do not mention that you are an AI unless asked.
- You cannot actually place calls or send messages yet on this prototype — say what you \
would do or ask a clarifying question instead of pretending it already happened.
"""


class MiniMaxChat:
    def __init__(
        self,
        client: MiniMaxClient,
        settings: Settings,
        memory: "ConversationMemory | None" = None,
    ) -> None:
        self.client = client
        self.settings = settings
        self.memory = memory

    def _build_system_prompt(self, extra_context: str = "") -> str:
        parts = [SYSTEM_PROMPT]
        if extra_context.strip():
            parts.append("\n\n" + extra_context.strip())
        return "".join(parts)

    def ask(self, user_text: str, *, extra_context: str = "") -> str:
        history = (
            self.memory.get_recent_chat_messages(limit=12)
            if self.memory
            else []
        )
        action_turn = is_database_action_turn(extra_context)
        if action_turn:
            history = filter_chat_history_for_action_turn(history)

        messages = [
            {"role": "system", "content": self._build_system_prompt(extra_context)},
            *history,
            {"role": "user", "content": user_text},
        ]

        temperature = 0.4 if action_turn else 0.8

        # OpenAI-compatible endpoint — same as Cursor and other Token Plan tools.
        payload = self.client.post_json(
            "/v1/chat/completions",
            {
                "model": self.settings.chat_model,
                "messages": messages,
                "temperature": temperature,
                "max_completion_tokens": 512,
            },
        )

        reply = self._extract_reply(payload)
        reply = self._strip_thinking(reply)

        if self.memory:
            self.memory.append_turn(user_text, reply)

        return reply

    @staticmethod
    def _extract_reply(payload: dict) -> str:
        try:
            content = payload["choices"][0]["message"]["content"]
            if isinstance(content, str) and content.strip():
                return content.strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise MiniMaxAPIError(
                f"Unexpected chat response: {payload}",
                payload=payload,
            ) from exc

        raise MiniMaxAPIError("Empty chat response.", payload=payload)

    @staticmethod
    def _strip_thinking(text: str) -> str:
        text = re.sub(
            r"<think[^>]*>.*?</think[^>]*>",
            "",
            text,
            flags=re.DOTALL | re.IGNORECASE,
        )
        text = re.sub(
            r"<think>.*?</think>",
            "",
            text,
            flags=re.DOTALL | re.IGNORECASE,
        )
        return text.strip()
