"""Alarm storage and scheduling queries."""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from memory.db import connect
from pebble_time.clock import LocalClock


@dataclass
class Alarm:
    id: str
    created_at: str
    fire_at: str
    label: str
    status: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Alarm:
        return cls(
            id=row["id"],
            created_at=row["created_at"],
            fire_at=row["fire_at"],
            label=row["label"],
            status=row["status"],
        )


class AlarmStore:
    def __init__(
        self,
        base_dir: Path | None = None,
        clock: LocalClock | None = None,
    ) -> None:
        self.base_dir = (base_dir or Path("memory")).resolve()
        self.clock = clock or LocalClock()
        self.conn = connect(self.base_dir)

    def schedule(self, fire_at: datetime, label: str) -> Alarm:
        if fire_at.tzinfo is None:
            fire_at = fire_at.replace(tzinfo=self.clock.now().tzinfo)
        now = self.clock.now()
        if fire_at <= now:
            raise ValueError("Alarm time must be in the future.")

        alarm_id = str(uuid.uuid4())
        created = now.isoformat(timespec="seconds")
        fire_iso = fire_at.isoformat(timespec="seconds")
        self.conn.execute(
            """
            INSERT INTO alarms (id, created_at, fire_at, label, status)
            VALUES (?, ?, ?, ?, 'scheduled')
            """,
            (alarm_id, created, fire_iso, label.strip() or "Alarm"),
        )
        self.conn.commit()
        return self.get(alarm_id)

    def get(self, alarm_id: str) -> Alarm:
        row = self.conn.execute(
            "SELECT * FROM alarms WHERE id = ?", (alarm_id,)
        ).fetchone()
        if not row:
            raise KeyError(alarm_id)
        return Alarm.from_row(row)

    def list_scheduled(self, *, limit: int = 20) -> list[Alarm]:
        now_iso = self.clock.now().isoformat(timespec="seconds")
        rows = self.conn.execute(
            """
            SELECT * FROM alarms
            WHERE status = 'scheduled' AND fire_at > ?
            ORDER BY fire_at ASC
            LIMIT ?
            """,
            (now_iso, limit),
        ).fetchall()
        return [Alarm.from_row(r) for r in rows]

    def due_alarms(self) -> list[Alarm]:
        now_iso = self.clock.now().isoformat(timespec="seconds")
        rows = self.conn.execute(
            """
            SELECT * FROM alarms
            WHERE status = 'scheduled' AND fire_at <= ?
            ORDER BY fire_at ASC
            """,
            (now_iso,),
        ).fetchall()
        return [Alarm.from_row(r) for r in rows]

    def mark_fired(self, alarm_id: str) -> None:
        self.conn.execute(
            """
            UPDATE alarms SET status = 'fired'
            WHERE id = ? AND status = 'scheduled'
            """,
            (alarm_id,),
        )
        self.conn.commit()

    def cancel_matching(self, query: str, *, limit: int = 1) -> list[Alarm]:
        scheduled = self.list_scheduled(limit=50)
        if not scheduled:
            return []

        q = query.lower().strip()
        matched: list[Alarm] = []
        for alarm in scheduled:
            if q in alarm.label.lower() or q in alarm.fire_at.lower():
                matched.append(alarm)
        if not matched and len(scheduled) == 1:
            matched = [scheduled[0]]

        cancelled: list[Alarm] = []
        for alarm in matched[:limit]:
            self.conn.execute(
                "UPDATE alarms SET status = 'cancelled' WHERE id = ?",
                (alarm.id,),
            )
            cancelled.append(alarm)
        self.conn.commit()
        return cancelled

    def next_alarm_snippet(self) -> str:
        scheduled = self.list_scheduled(limit=1)
        if not scheduled:
            return "No alarms are currently scheduled."
        alarm = scheduled[0]
        return f'Next alarm: "{alarm.label}" at {alarm.fire_at}.'

    def format_for_prompt(self, alarms: list[Alarm] | None = None) -> str:
        alarms = alarms if alarms is not None else self.list_scheduled()
        if not alarms:
            return (
                "System: SCHEDULED ALARMS — none set. "
                "Tell the user they have no upcoming alarms."
            )
        lines = [
            f"System: SCHEDULED ALARMS ({len(alarms)}) — read to the user:",
        ]
        for i, alarm in enumerate(alarms, 1):
            lines.append(f'{i}. "{alarm.label}" at {alarm.fire_at}')
        return "\n".join(lines)


def parse_fire_at(value: str, clock: LocalClock) -> datetime | None:
    """Parse ISO datetime from router JSON."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=clock.now().tzinfo)
    return dt


def alarm_from_route(
    data: dict | None,
    clock: LocalClock,
) -> tuple[datetime, str] | None:
    if not data or not isinstance(data, dict):
        return None
    label = (data.get("label") or "Alarm").strip()
    fire_at = parse_fire_at(data.get("fire_at") or "", clock)
    if not fire_at:
        return None
    return fire_at, label
