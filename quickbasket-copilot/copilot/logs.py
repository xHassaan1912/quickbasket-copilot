"""Structured JSON Lines logging and log summarization for QuickBasket Copilot."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
from typing import Any

from copilot.safety import mask_pii

_MESSAGE_TEXT_MAX_CHARS = 500
_BLOCKED_TEXT_MAX_CHARS = 200
_SUMMARY_KEYS: tuple[str, ...] = (
    "messages_in",
    "messages_out",
    "tool_calls",
    "tool_errors",
    "blocked",
    "refunds_approved",
    "refunds_rejected",
    "errors",
)


def _active_secrets() -> tuple[str, ...]:
    """Collect any configured API key values from the environment to scrub from logs."""
    secrets: list[str] = []
    for env_var in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "LANGSMITH_API_KEY"):
        value = os.getenv(env_var, "").strip()
        if value:
            secrets.append(value)
    return tuple(secrets)


def _sanitize_text(text: str, secrets: tuple[str, ...]) -> str:
    """Remove any configured API keys and mask personal data in a string."""
    cleaned = text
    for secret in secrets:
        if secret in cleaned:
            cleaned = cleaned.replace(secret, "[REDACTED_KEY]")
    return mask_pii(cleaned)


def _sanitize_value(value: Any, secrets: tuple[str, ...]) -> Any:
    """Recursively mask personal data and secrets across strings, dicts, and sequences."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return _sanitize_text(value, secrets)
    if isinstance(value, dict):
        return {
            _sanitize_text(str(key), secrets): _sanitize_value(val, secrets)
            for key, val in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item, secrets) for item in value]
    return _sanitize_text(str(value), secrets)


def log_event(
    path: str | Path,
    event: str,
    level: str = "INFO",
    **fields: Any,
) -> dict[str, Any]:
    """Write one privacy-masked JSONL event line to path and return the entry dict."""
    secrets = _active_secrets()
    entry: dict[str, Any] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "level": str(level).upper(),
        "event": str(event),
    }

    for key, value in fields.items():
        if key == "thread_id" and value is None:
            continue
        entry[key] = _sanitize_value(value, secrets)

    if event in {"message_in", "message_out"} and isinstance(entry.get("text"), str):
        entry["text"] = entry["text"][:_MESSAGE_TEXT_MAX_CHARS]
    elif event == "guardrail_blocked" and isinstance(entry.get("text"), str):
        entry["text"] = entry["text"][:_BLOCKED_TEXT_MAX_CHARS]

    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")

    return entry


def _iter_log_entries(path: str | Path) -> list[dict[str, Any]]:
    """Read valid JSON object lines from a JSONL file, ignoring blank or corrupt lines."""
    log_path = Path(path)
    if not log_path.exists():
        return []
    entries: list[dict[str, Any]] = []
    for raw_line in log_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            entries.append(parsed)
    return entries


def summarize_logs(path: str | Path) -> dict[str, int]:
    """Compute the 8 contract summary counters from a JSONL log file."""
    counts: dict[str, int] = {key: 0 for key in _SUMMARY_KEYS}
    for entry in _iter_log_entries(path):
        event = entry.get("event")
        level = str(entry.get("level", "")).upper()

        if event == "message_in":
            counts["messages_in"] += 1
        elif event == "message_out":
            counts["messages_out"] += 1
        elif event == "tool_call":
            counts["tool_calls"] += 1
            if entry.get("ok") is False:
                counts["tool_errors"] += 1
        elif event in {"guardrail_blocked", "prompt_leak_blocked"}:
            counts["blocked"] += 1
        elif event == "approval" and entry.get("tool") == "issue_refund":
            decision = entry.get("decision")
            if decision in {"approve", "auto"}:
                counts["refunds_approved"] += 1
            elif decision == "reject":
                counts["refunds_rejected"] += 1

        if level == "ERROR":
            counts["errors"] += 1

    return counts


def read_last_logs(path: str | Path, last: int = 20) -> list[dict[str, Any]]:
    """Return the last N parsed log entries from path (empty list if missing)."""
    if last <= 0:
        return []
    entries = _iter_log_entries(path)
    return entries[-last:]
