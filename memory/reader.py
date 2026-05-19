"""Read all pebble.db content for the local memory viewer."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from memory.db import connect, db_path

NOTE_TYPE_ORDER = ("task", "idea", "fact", "event")


def fetch_all(base_dir: Path | None = None) -> dict[str, Any]:
    base = (base_dir or Path("memory")).resolve()
    path = db_path(base)

    if not path.is_file():
        return _empty_payload(path)

    conn = connect(base)
    try:
        return _build_payload(conn, path)
    finally:
        conn.close()


def _empty_payload(path: Path) -> dict[str, Any]:
    return {
        "database_path": str(path),
        "exists": False,
        "fetched_at": _now_iso(),
        "summary": {
            "notes_total": 0,
            "notes_active": 0,
            "notes_deleted": 0,
            "notes_by_type": {t: 0 for t in NOTE_TYPE_ORDER},
            "chat_sessions": 0,
            "chat_turns": 0,
            "scheduled_alarms": 0,
        },
        "alarms": [],
        "notes_by_type": {t: [] for t in NOTE_TYPE_ORDER},
        "tasks_done": [],
        "open_task_count": 0,
        "notes_deleted": [],
        "chat_sessions": [],
        "meta": {},
    }


def _build_payload(conn: sqlite3.Connection, path: Path) -> dict[str, Any]:
    meta_rows = conn.execute("SELECT key, value FROM db_meta ORDER BY key").fetchall()
    meta = {r["key"]: r["value"] for r in meta_rows}

    note_rows = conn.execute(
        "SELECT * FROM notes ORDER BY created_at DESC"
    ).fetchall()

    notes_by_type: dict[str, list[dict[str, Any]]] = {t: [] for t in NOTE_TYPE_ORDER}
    notes_deleted: list[dict[str, Any]] = []
    tasks_done: list[dict[str, Any]] = []
    counts_by_type = {t: 0 for t in NOTE_TYPE_ORDER}
    open_task_count = 0
    active_count = 0
    deleted_count = 0

    for row in note_rows:
        note = _note_dict(row)
        if note["status"] == "deleted":
            deleted_count += 1
            notes_deleted.append(note)
            continue
        active_count += 1
        ntype = note["note_type"]
        if ntype == "task" and note["status"] == "done":
            tasks_done.append(note)
            continue
        if ntype == "task" and note["status"] == "active":
            open_task_count += 1
        if ntype in notes_by_type:
            notes_by_type[ntype].append(note)
            counts_by_type[ntype] += 1
        else:
            notes_by_type.setdefault(ntype, []).append(note)

    sessions = conn.execute(
        "SELECT id, started_at FROM chat_sessions ORDER BY started_at DESC"
    ).fetchall()

    chat_sessions: list[dict[str, Any]] = []
    turn_total = 0
    for sess in sessions:
        turns = conn.execute(
            """
            SELECT id, timestamp, user_text, assistant_text
            FROM chat_turns
            WHERE session_id = ?
            ORDER BY id ASC
            """,
            (sess["id"],),
        ).fetchall()
        turn_total += len(turns)
        chat_sessions.append(
            {
                "session_id": sess["id"],
                "started_at": sess["started_at"],
                "turn_count": len(turns),
                "turns": [
                    {
                        "id": t["id"],
                        "timestamp": t["timestamp"],
                        "user": t["user_text"],
                        "assistant": t["assistant_text"],
                    }
                    for t in turns
                ],
            }
        )

    alarm_rows = conn.execute(
        """
        SELECT id, created_at, fire_at, label, status FROM alarms
        WHERE status = 'scheduled'
        ORDER BY fire_at ASC
        """
    ).fetchall()
    alarms = [
        {
            "id": r["id"],
            "created_at": r["created_at"],
            "fire_at": r["fire_at"],
            "label": r["label"],
            "status": r["status"],
        }
        for r in alarm_rows
    ]

    return {
        "database_path": str(path),
        "exists": True,
        "fetched_at": _now_iso(),
        "summary": {
            "notes_total": active_count + deleted_count,
            "notes_active": active_count,
            "notes_deleted": deleted_count,
            "notes_by_type": counts_by_type,
            "open_task_count": open_task_count,
            "chat_sessions": len(chat_sessions),
            "chat_turns": turn_total,
            "scheduled_alarms": len(alarms),
        },
        "alarms": alarms,
        "notes_by_type": notes_by_type,
        "tasks_done": tasks_done,
        "open_task_count": open_task_count,
        "notes_deleted": notes_deleted,
        "chat_sessions": chat_sessions,
        "meta": meta,
    }


def _note_dict(row: sqlite3.Row) -> dict[str, Any]:
    tags = row["tags"] or "[]"
    metadata = row["metadata"] or "{}"
    try:
        tags_parsed = json.loads(tags)
    except json.JSONDecodeError:
        tags_parsed = []
    try:
        metadata_parsed = json.loads(metadata)
    except json.JSONDecodeError:
        metadata_parsed = {}

    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "note_type": row["note_type"],
        "title": row["title"],
        "body": row["body"],
        "summary": row["summary"],
        "tags": tags_parsed,
        "status": row["status"],
        "event_at": row["event_at"],
        "metadata": metadata_parsed,
        "source": row["source"],
    }


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
