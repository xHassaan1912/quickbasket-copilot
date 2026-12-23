"""Vercel ASGI entrypoint serving FastAPI backend + Customer Care frontend."""

from __future__ import annotations

from pathlib import Path
import sys

from fastapi.responses import FileResponse

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from copilot.api import create_app  # noqa: E402

FRONTEND_DIR = ROOT_DIR / "frontend"

app = create_app(log_path="/tmp/copilot.jsonl")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    """Serve the QuickBasket Customer Care Portal HTML on Vercel."""
    return FileResponse(
        FRONTEND_DIR / "index.html",
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/styles.css", include_in_schema=False)
def serve_styles() -> FileResponse:
    """Serve the Customer Care Portal stylesheet on Vercel."""
    return FileResponse(
        FRONTEND_DIR / "styles.css",
        media_type="text/css; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/app.js", include_in_schema=False)
def serve_script() -> FileResponse:
    """Serve the Customer Care Portal script on Vercel."""
    return FileResponse(
        FRONTEND_DIR / "app.js",
        media_type="application/javascript; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )
