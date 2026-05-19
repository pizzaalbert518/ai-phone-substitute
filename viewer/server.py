"""Local web UI to inspect pebble.db (notes + chat)."""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Project root on sys.path when run as script
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from config import load_settings
from memory.reader import fetch_all

_STATIC = Path(__file__).parent / "static"
_DEFAULT_PORT = 8765


class MemoryViewerHandler(BaseHTTPRequestHandler):
    memory_dir: Path = Path("memory")

    def log_message(self, format: str, *args) -> None:
        print(f"[viewer] {self.address_string()} - {format % args}")

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            self._serve_file(_STATIC / "index.html", "text/html; charset=utf-8")
        elif self.path == "/api/data":
            self._serve_json(fetch_all(self.memory_dir))
        else:
            self.send_error(404, "Not found")

    def _serve_file(self, path: Path, content_type: str) -> None:
        if not path.is_file():
            self.send_error(404, "File not found")
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_json(self, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def run(host: str = "127.0.0.1", port: int = _DEFAULT_PORT, memory_dir: Path | None = None) -> None:
    memory_dir = (memory_dir or Path(load_settings().memory_dir)).resolve()

    class Handler(MemoryViewerHandler):
        pass

    Handler.memory_dir = memory_dir

    server = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}/"
    print("Pebble Memory Viewer")
    print(f"  Database: {memory_dir / 'pebble.db'}")
    print(f"  Open:     {url}")
    print("  Press Ctrl+C to stop.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        server.server_close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="View pebble.db in the browser")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=_DEFAULT_PORT)
    args = parser.parse_args()
    run(host=args.host, port=args.port)
