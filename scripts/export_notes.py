"""Export active notes to JSON (backup only — primary store is pebble.db)."""

from pathlib import Path

from config import load_settings
from memory.notes import NotesStore


def main() -> None:
    settings = load_settings()
    store = NotesStore(Path(settings.memory_dir))
    path = store.export_json()
    print(f"Exported to {path}")


if __name__ == "__main__":
    main()
