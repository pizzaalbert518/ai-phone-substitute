from abc import ABC, abstractmethod


class RecordTrigger(ABC):
    """Swap this implementation when moving to a physical button on Raspberry Pi."""

    @abstractmethod
    def wait_for_start(self) -> None:
        """Block until the user wants to start recording."""

    @abstractmethod
    def wait_for_stop(self) -> None:
        """Block until the user wants to stop recording."""
