"""Chat session history in SQLite — saved always, not injected unless searched."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from memory.db import connect, migrate_json_sessions


@dataclass
class Turn:
    timestamp: str
    user: str
    assistant: str


class ConversationMemory:
    """
    Saves every conversation turn to memory/pebble.db (chat_turns table).
    Does not load full history into the model by default — use search when needed.
    """

    def __init__(
        self,
        base_dir: Path | None = None,
        max_context_chars: int = 6000,
        max_turns_in_prompt: int = 40,
    ) -> None:
        self.base_dir = (base_dir or Path("memory")).resolve()
        self.max_context_chars = max_context_chars
        self.max_turns_in_prompt = max_turns_in_prompt

        self.conn = connect(self.base_dir)
        migrate_json_sessions(self.conn, self.base_dir)

        self._session_id = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S")
        started_at = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            "INSERT INTO chat_sessions (id, started_at) VALUES (?, ?)",
            (self._session_id, started_at),
        )
        self.conn.commit()

    def append_turn(self, user: str, assistant: str) -> None:
        ts = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            """
            INSERT INTO chat_turns (session_id, timestamp, user_text, assistant_text)
            VALUES (?, ?, ?, ?)
            """,
            (self._session_id, ts, user.strip(), assistant.strip()),
        )
        self.conn.commit()

    def get_recent_chat_messages(self, limit: int = 12) -> list[dict[str, str]]:
        """Recent turns from the current session only (short-term context)."""
        rows = self.conn.execute(
            """
            SELECT user_text, assistant_text FROM chat_turns
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (self._session_id, limit),
        ).fetchall()
        messages: list[dict[str, str]] = []
        for row in reversed(rows):
            messages.append({"role": "user", "content": row["user_text"]})
            messages.append({"role": "assistant", "content": row["assistant_text"]})
        return messages

    def search_chat(self, query: str, *, limit: int = 10) -> list[Turn]:
        """Search past conversations on demand (not used in default prompt)."""
        like = f"%{query.strip()}%"
        rows = self.conn.execute(
            """
            SELECT timestamp, user_text, assistant_text FROM chat_turns
            WHERE user_text LIKE ? OR assistant_text LIKE ?
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (like, like, limit),
        ).fetchall()
        return [
            Turn(
                timestamp=r["timestamp"],
                user=r["user_text"],
                assistant=r["assistant_text"],
            )
            for r in rows
        ]

    def build_context_block(self) -> str:
        """Legacy hook — disabled by default; chat is retrieved on demand."""
        return ""

    def format_chat_search_for_prompt(self, turns: list[Turn]) -> str:
        if not turns:
            return ""
        lines = ["Relevant excerpts from past conversations:"]
        for turn in turns:
            date = turn.timestamp[:10]
            lines.append(f"[{date}] User: {turn.user}")
            lines.append(f"[{date}] Assistant: {turn.assistant}")
        return "\n".join(lines)
