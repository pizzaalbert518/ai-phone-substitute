"""Local date/time awareness for prompts and alarm scheduling."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo


class LocalClock:
    def __init__(self, timezone: str | None = None) -> None:
        self._tz_name = timezone
        self._tz = self._resolve_tz(timezone)

    @staticmethod
    def _resolve_tz(timezone: str | None) -> ZoneInfo:
        if timezone:
            return ZoneInfo(timezone)
        return datetime.now().astimezone().tzinfo or ZoneInfo("UTC")

    def now(self) -> datetime:
        return datetime.now(self._tz)

    @property
    def timezone_label(self) -> str:
        if self._tz_name:
            return self._tz_name
        now = self.now()
        return str(now.tzinfo) if now.tzinfo else "local"

    def format_for_prompt(self) -> str:
        now = self.now()
        return (
            f"Current local date and time: {now.strftime('%A, %d %B %Y, %H:%M')} "
            f"({self.timezone_label}). "
            f"ISO: {now.isoformat(timespec='seconds')}. "
            f"Use this for alarms, scheduling, and time questions — it updates every turn."
        )

    def format_for_router(self) -> str:
        now = self.now()
        return (
            f"NOW = {now.strftime('%A %Y-%m-%d %H:%M')} ({self.timezone_label}), "
            f"ISO {now.isoformat(timespec='seconds')}"
        )
