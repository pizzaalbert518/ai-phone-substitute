from triggers.base import RecordTrigger


class EnterKeyTrigger(RecordTrigger):
    def wait_for_start(self) -> None:
        input("Press Enter to start recording...")

    def wait_for_stop(self) -> None:
        input("Press Enter to stop recording...")
