"""Structured notes: tasks, ideas, facts, events — searchable on demand."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from memory.db import connect, migrate_json_sessions

NOTE_TYPES = frozenset({"task", "idea", "fact", "event"})


@dataclass
class Note:
    id: str
    created_at: str
    updated_at: str
    note_type: str
    title: str
    body: str
    summary: str
    tags: list[str]
    status: str
    event_at: str | None
    metadata: dict[str, Any]
    source: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Note:
        return cls(
            id=row["id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            note_type=row["note_type"],
            title=row["title"],
            body=row["body"],
            summary=row["summary"] or "",
            tags=json.loads(row["tags"] or "[]"),
            status=row["status"],
            event_at=row["event_at"],
            metadata=json.loads(row["metadata"] or "{}"),
            source=row["source"],
        )


class NotesStore:
    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = (base_dir or Path("memory")).resolve()
        self.conn = connect(self.base_dir)
        migrate_json_sessions(self.conn, self.base_dir)

    def save(
        self,
        *,
        note_type: str,
        title: str,
        body: str,
        summary: str = "",
        tags: list[str] | None = None,
        status: str = "active",
        event_at: str | None = None,
        metadata: dict[str, Any] | None = None,
        source: str = "voice",
        note_id: str | None = None,
    ) -> Note:
        if note_type not in NOTE_TYPES:
            raise ValueError(f"Invalid note_type: {note_type}")

        now = _utc_now()
        note_id = note_id or str(uuid.uuid4())
        tags = tags or []
        metadata = metadata or {}

        if note_type == "task" and status not in ("active", "done"):
            status = "active"

        self.conn.execute(
            """
            INSERT INTO notes (
                id, created_at, updated_at, note_type, title, body, summary,
                tags, status, event_at, metadata, source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                note_id,
                now,
                now,
                note_type,
                title.strip(),
                body.strip(),
                summary.strip(),
                json.dumps(tags, ensure_ascii=False),
                status,
                event_at,
                json.dumps(metadata, ensure_ascii=False),
                source,
            ),
        )
        self._index_fts(note_id, title, body, summary, tags)
        self.conn.commit()
        return self.get(note_id)

    def get(self, note_id: str) -> Note:
        row = self.conn.execute(
            "SELECT * FROM notes WHERE id = ? AND status != 'deleted'",
            (note_id,),
        ).fetchone()
        if not row:
            raise KeyError(f"Note not found: {note_id}")
        return Note.from_row(row)

    def search(self, query: str, *, limit: int = 8) -> list[Note]:
        query = query.strip()
        if not query:
            return []

        fts_query = _fts_query(query)
        rows: list[sqlite3.Row] = []
        if fts_query:
            rows = self.conn.execute(
                """
                SELECT n.* FROM notes_fts f
                JOIN notes n ON n.id = f.note_id
                WHERE notes_fts MATCH ? AND n.status != 'deleted'
                ORDER BY rank
                LIMIT ?
                """,
                (fts_query, limit),
            ).fetchall()

        if len(rows) < limit:
            seen = {r["id"] for r in rows}
            like = f"%{query}%"
            extra = self.conn.execute(
                """
                SELECT * FROM notes
                WHERE status != 'deleted'
                  AND (
                    title LIKE ? OR body LIKE ? OR summary LIKE ? OR tags LIKE ?
                  )
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (like, like, like, like, limit * 2),
            ).fetchall()
            for row in extra:
                if row["id"] not in seen:
                    rows.append(row)
                    seen.add(row["id"])
                if len(rows) >= limit:
                    break

        return [Note.from_row(r) for r in rows]

    def list_open_tasks(self, *, limit: int = 20) -> list[Note]:
        rows = self.conn.execute(
            """
            SELECT * FROM notes
            WHERE note_type = 'task' AND status = 'active'
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [Note.from_row(r) for r in rows]

    def list_facts_with_metric(self, metric_name: str, *, limit: int = 30) -> list[Note]:
        """Facts/logs that track a numeric metric (e.g. running_distance_km)."""
        rows = self.conn.execute(
            """
            SELECT * FROM notes
            WHERE note_type = 'fact' AND status != 'deleted'
              AND (
                metadata LIKE ? OR body LIKE ? OR tags LIKE ?
              )
            ORDER BY created_at ASC
            LIMIT ?
            """,
            (f"%{metric_name}%", f"%{metric_name}%", f"%{metric_name}%", limit),
        ).fetchall()
        return [Note.from_row(r) for r in rows]

    def delete_by_id(self, note_id: str) -> bool:
        row = self.conn.execute(
            "SELECT id FROM notes WHERE id = ? AND status != 'deleted'",
            (note_id,),
        ).fetchone()
        if not row:
            return False
        self.conn.execute(
            "UPDATE notes SET status = 'deleted', updated_at = ? WHERE id = ?",
            (_utc_now(), note_id),
        )
        self.conn.execute("DELETE FROM notes_fts WHERE note_id = ?", (note_id,))
        self.conn.commit()
        return True

    def delete_matching(self, query: str, *, limit: int = 3) -> list[Note]:
        """Soft-delete up to `limit` notes best matching the query."""
        candidates = self.search(query, limit=limit)
        deleted: list[Note] = []
        for note in candidates:
            if self.delete_by_id(note.id):
                deleted.append(note)
        return deleted

    def mark_task_done(self, note_id: str) -> bool:
        cur = self.conn.execute(
            """
            UPDATE notes SET status = 'done', updated_at = ?
            WHERE id = ? AND note_type = 'task' AND status = 'active'
            """,
            (_utc_now(), note_id),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def resolve_active_task(
        self,
        query: str,
        recent_messages: list[dict[str, str]] | None = None,
    ) -> Note | None:
        """Pick the task the user means (search, chat context, or only open task)."""
        tasks = self.list_open_tasks()
        if not tasks:
            return None

        matched = _best_task_match(tasks, query)
        if matched:
            return matched

        cleaned = _strip_task_boilerplate(query)
        if cleaned:
            for task in tasks:
                if _task_matches_text(task, cleaned):
                    return task
            for note in self.search(cleaned, limit=8):
                if note.note_type == "task" and note.status == "active":
                    return note

        if recent_messages:
            blob = "\n".join(m.get("content", "") for m in recent_messages[-10:])
            blob_lower = blob.lower()
            for task in tasks:
                title_lower = task.title.lower()
                if title_lower in blob_lower or task.body.lower() in blob_lower:
                    return task
                for word in title_lower.split():
                    if len(word) > 3 and word in blob_lower:
                        return task

        if len(tasks) == 1:
            return tasks[0]
        return None

    def complete_task(
        self,
        query: str,
        recent_messages: list[dict[str, str]] | None = None,
    ) -> Note | None:
        """User finished a task — remove it (same as delete, not mark done)."""
        task = self.resolve_active_task(query, recent_messages)
        if task and self.delete_by_id(task.id):
            return task
        return None

    def delete_task(
        self,
        query: str,
        recent_messages: list[dict[str, str]] | None = None,
    ) -> Note | None:
        task = self.resolve_active_task(query, recent_messages)
        if task and self.delete_by_id(task.id):
            return task
        return None

    def format_open_tasks_list(self, tasks: list[Note] | None = None) -> str:
        """Active tasks only — done/deleted tasks are excluded."""
        tasks = tasks if tasks is not None else self.list_open_tasks()
        done_count = self._count_tasks_by_status("done")
        if not tasks:
            msg = (
                "System: OPEN TASKS (active only) — count is 0. "
                "Tell the user they have no open tasks right now."
            )
            if done_count:
                msg += f" ({done_count} completed task(s) exist but are not open.)"
            msg += " Do not invent tasks. Do not say you cannot look up tasks."
            return msg
        lines = [
            f"System: OPEN TASKS (active only) — count is {len(tasks)}. "
            "Read every item below to the user:",
        ]
        for i, task in enumerate(tasks, 1):
            lines.append(
                f"{i}. {task.title} — {task.summary or task.body}"
            )
        lines.append(
            "This is the complete list of OPEN tasks. "
            "Do not say there are none. Do not say you cannot look up tasks."
        )
        return "\n".join(lines)

    def _count_tasks_by_status(self, status: str) -> int:
        row = self.conn.execute(
            """
            SELECT COUNT(*) AS c FROM notes
            WHERE note_type = 'task' AND status = ?
            """,
            (status,),
        ).fetchone()
        return int(row["c"]) if row else 0

    def export_json(self, path: Path | None = None) -> Path:
        """Backup all active notes to JSON (export only, not primary storage)."""
        path = path or self.base_dir / "exports" / f"notes_{_utc_now()[:10]}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = self.conn.execute(
            "SELECT * FROM notes WHERE status != 'deleted' ORDER BY created_at"
        ).fetchall()
        payload = {
            "exported_at": _utc_now(),
            "notes": [asdict(Note.from_row(r)) for r in rows],
        }
        path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return path

    def format_for_prompt(self, notes: list[Note]) -> str:
        if not notes:
            return "No matching notes found."

        lines = ["Relevant saved notes (use only these — do not invent others):"]
        for note in notes:
            tags = ", ".join(note.tags) if note.tags else "none"
            meta = ""
            if note.metadata:
                meta = f" Metadata: {json.dumps(note.metadata, ensure_ascii=False)}."
            event = f" Event time: {note.event_at}." if note.event_at else ""
            lines.append(
                f"- [{note.note_type}] {note.title} (id={note.id[:8]}, "
                f"status={note.status}, {note.created_at[:10]}). "
                f"{note.summary or note.body}{event} Tags: {tags}.{meta}"
            )
        return "\n".join(lines)

    def _index_fts(
        self,
        note_id: str,
        title: str,
        body: str,
        summary: str,
        tags: list[str],
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO notes_fts (note_id, title, body, summary, tags)
            VALUES (?, ?, ?, ?, ?)
            """,
            (note_id, title, body, summary, " ".join(tags)),
        )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


_TASK_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "task",
        "tasks",
        "it",
        "that",
        "this",
        "delete",
        "remove",
        "forget",
        "can",
        "you",
        "please",
        "my",
        "done",
        "check",
        "off",
        "mark",
        "complete",
        "completed",
        "finished",
        "okay",
        "ok",
        "yeah",
        "so",
        "now",
        "is",
        "was",
    }
)


def _strip_task_boilerplate(query: str) -> str:
    words = []
    for raw in query.lower().split():
        w = "".join(c for c in raw if c.isalnum())
        if w and w not in _TASK_STOPWORDS and len(w) > 1:
            words.append(w)
    return " ".join(words)


def _task_matches_text(task: Note, text: str) -> bool:
    text = text.lower()
    return text in task.title.lower() or text in task.body.lower()


def _best_task_match(tasks: list[Note], query: str) -> Note | None:
    """Prefer tasks whose title/body words appear in the user's message."""
    import re

    qlower = query.lower()
    best: Note | None = None
    best_score = 0
    for task in tasks:
        score = 0
        title = task.title.lower()
        body = task.body.lower()
        if title in qlower or qlower in title:
            score += 30
        for word in re.findall(r"[a-z0-9']+", qlower):
            if len(word) < 3:
                continue
            if word in title:
                score += 12
            if word in body:
                score += 6
        if score > best_score:
            best_score = score
            best = task
    return best if best_score > 0 else None


def _fts_query(text: str) -> str:
    """Turn natural language into a safe FTS5 AND query."""
    tokens = []
    for raw in text.split():
        word = "".join(c for c in raw if c.isalnum() or c in ("_", "-"))
        if len(word) >= 2:
            tokens.append(f'"{word}"')
    return " AND ".join(tokens) if tokens else ""
