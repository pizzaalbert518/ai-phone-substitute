"""Start the local memory viewer (shortcut entry point)."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from viewer.server import run

if __name__ == "__main__":
    run()
