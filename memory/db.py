"""Single SQLite database for chat history and structured notes."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1


def db_path(base_dir: Path) -> Path:
    return base_dir / "pebble.db"


def connect(base_dir: Path) -> sqlite3.Connection:
    base_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path(base_dir), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _init_schema(conn)
    return conn


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS db_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chat_sessions (
            id TEXT PRIMARY KEY,
            started_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chat_turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL REFERENCES chat_sessions(id),
            timestamp TEXT NOT NULL,
            user_text TEXT NOT NULL,
            assistant_text TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_chat_turns_session
            ON chat_turns(session_id);
        CREATE INDEX IF NOT EXISTS idx_chat_turns_timestamp
            ON chat_turns(timestamp);

        CREATE TABLE IF NOT EXISTS notes (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            note_type TEXT NOT NULL CHECK (
                note_type IN ('task', 'idea', 'fact', 'event')
            ),
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            tags TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'active',
            event_at TEXT,
            metadata TEXT NOT NULL DEFAULT '{}',
            source TEXT NOT NULL DEFAULT 'voice'
        );

        CREATE INDEX IF NOT EXISTS idx_notes_type_status
            ON notes(note_type, status);
        CREATE INDEX IF NOT EXISTS idx_notes_created
            ON notes(created_at);

        CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
            note_id UNINDEXED,
            title,
            body,
            summary,
            tags,
            tokenize='porter unicode61'
        );

        CREATE TABLE IF NOT EXISTS alarms (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            fire_at TEXT NOT NULL,
            label TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled'
                CHECK (status IN ('scheduled', 'fired', 'cancelled'))
        );

        CREATE INDEX IF NOT EXISTS idx_alarms_status_fire
            ON alarms(status, fire_at);
        """
    )
    conn.execute(
        "INSERT OR IGNORE INTO db_meta (key, value) VALUES ('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()


def migrate_json_sessions(conn: sqlite3.Connection, base_dir: Path) -> int:
    """Import legacy memory/sessions/*.json into SQLite once."""
    row = conn.execute(
        "SELECT value FROM db_meta WHERE key = 'json_sessions_migrated'"
    ).fetchone()
    if row and row["value"] == "1":
        return 0

    sessions_dir = base_dir / "sessions"
    if not sessions_dir.is_dir():
        conn.execute(
            "INSERT OR REPLACE INTO db_meta (key, value) VALUES "
            "('json_sessions_migrated', '1')"
        )
        conn.commit()
        return 0

    imported = 0
    for path in sorted(sessions_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue

        session_id = data.get("session_id") or path.stem
        started_at = data.get("started_at") or session_id
        conn.execute(
            "INSERT OR IGNORE INTO chat_sessions (id, started_at) VALUES (?, ?)",
            (session_id, started_at),
        )
        for item in data.get("turns", []):
            conn.execute(
                """
                INSERT INTO chat_turns (session_id, timestamp, user_text, assistant_text)
                SELECT ?, ?, ?, ?
                WHERE NOT EXISTS (
                    SELECT 1 FROM chat_turns
                    WHERE session_id = ? AND timestamp = ? AND user_text = ?
                )
                """,
                (
                    session_id,
                    item.get("timestamp", started_at),
                    item.get("user", ""),
                    item.get("assistant", ""),
                    session_id,
                    item.get("timestamp", started_at),
                    item.get("user", ""),
                ),
            )
            imported += 1

    conn.execute(
        "INSERT OR REPLACE INTO db_meta (key, value) VALUES "
        "('json_sessions_migrated', '1')"
    )
    conn.commit()
    return imported
