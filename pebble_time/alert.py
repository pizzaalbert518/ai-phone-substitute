"""Play an audible alert when an alarm fires."""

from __future__ import annotations

import sys

from pebble_time.alarms import Alarm


def play_alarm_alert(alarm: Alarm) -> None:
    print("\n" + "=" * 50)
    print(f"  ALARM: {alarm.label}")
    print(f"  Scheduled for {alarm.fire_at}")
    print("=" * 50 + "\n")

    if sys.platform == "win32":
        try:
            import winsound

            for _ in range(4):
                winsound.Beep(880, 350)
                winsound.Beep(660, 350)
        except Exception:
            pass
    else:
        print("\a", end="", flush=True)
