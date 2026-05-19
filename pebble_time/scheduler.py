"""Background thread that fires alarms when due."""

from __future__ import annotations

import threading
from typing import Callable

from pebble_time.alarms import Alarm, AlarmStore


class AlarmScheduler:
    def __init__(
        self,
        store: AlarmStore,
        on_fire: Callable[[Alarm], None],
        poll_interval: float = 1.0,
    ) -> None:
        self.store = store
        self.on_fire = on_fire
        self.poll_interval = poll_interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="alarm-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3.0)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                for alarm in self.store.due_alarms():
                    self.store.mark_fired(alarm.id)
                    try:
                        self.on_fire(alarm)
                    except Exception as exc:
                        print(f"[alarm] handler error: {exc}")
            except Exception as exc:
                print(f"[alarm] scheduler error: {exc}")
            self._stop.wait(self.poll_interval)
