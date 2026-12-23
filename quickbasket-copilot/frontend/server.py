"""Standalone zero-dependency static server for QuickBasket frontend on port 3000."""

from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

FRONTEND_DIR = Path(__file__).resolve().parent
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 3000


class FrontendHandler(SimpleHTTPRequestHandler):
    """Serve static frontend assets while blocking Python source files and caching."""

    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml",
    }

    def _is_blocked_path(self) -> bool:
        path = urlsplit(self.path).path.lower()
        return path.endswith(".py") or "/__pycache__" in path

    def do_GET(self) -> None:
        """Handle GET requests, returning 404 for blocked Python or cache paths."""
        if self._is_blocked_path():
            self.send_error(404, "Not found")
            return
        super().do_GET()

    def do_HEAD(self) -> None:
        """Handle HEAD requests, returning 404 for blocked Python or cache paths."""
        if self._is_blocked_path():
            self.send_error(404, "Not found")
            return
        super().do_HEAD()

    def end_headers(self) -> None:
        """Disable browser caching so UI edits reload immediately."""
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def create_frontend_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
) -> ThreadingHTTPServer:
    """Create a threaded HTTP server serving the static files in frontend/."""
    handler = partial(FrontendHandler, directory=str(FRONTEND_DIR))
    return ThreadingHTTPServer((host, port), handler)


def main(argv: list[str] | None = None) -> None:
    """Run the standalone QuickBasket frontend HTTP server."""
    parser = argparse.ArgumentParser(
        description="Serve QuickBasket Support Copilot frontend UI separately from FastAPI."
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help="Bind host (default: 127.0.0.1)")
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help="Bind port (default: 3000)",
    )
    args = parser.parse_args(argv)

    server = create_frontend_server(host=args.host, port=args.port)
    actual_port = server.server_address[1]
    print(f"QuickBasket Frontend running at http://{args.host}:{actual_port}", flush=True)
    print("Backend API expected at http://127.0.0.1:8000", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nFrontend server stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
