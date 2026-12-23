"""Configuration and chat model factory for QuickBasket Support Copilot."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.rate_limiters import InMemoryRateLimiter
from langchain_core.language_models.chat_models import BaseChatModel

DEFAULT_STORE_TODAY = "2026-12-21"
DEFAULT_REQUESTS_PER_MINUTE = 6.0
DEFAULT_MAX_RETRIES = 3


def _load_env() -> None:
    """Load settings from the project .env file without overriding existing env vars."""
    project_root = Path(__file__).resolve().parent.parent
    load_dotenv(dotenv_path=project_root / ".env", override=False)


def store_today() -> str:
    """Return the configured STORE_TODAY date string (for example '2026-12-21')."""
    _load_env()
    value = os.getenv("STORE_TODAY", "").strip()
    return value or DEFAULT_STORE_TODAY


def _parse_requests_per_minute() -> float:
    """Parse REQUESTS_PER_MINUTE from the environment and validate it is positive."""
    raw = os.getenv("REQUESTS_PER_MINUTE", "").strip()
    if not raw:
        return DEFAULT_REQUESTS_PER_MINUTE
    try:
        rpm = float(raw)
    except ValueError as exc:
        raise ValueError(
            f"Invalid REQUESTS_PER_MINUTE value {raw!r}. Must be a positive number."
        ) from exc
    if rpm <= 0:
        raise ValueError("REQUESTS_PER_MINUTE must be greater than 0.")
    return rpm


def get_model() -> BaseChatModel:
    """Create the configured chat model with retries and rate limiting.

    Reads GOOGLE_API_KEY, MODEL, and REQUESTS_PER_MINUTE from .env / environment.
    Does not set temperature so Gemini 3 models keep their default (1.0).
    """
    _load_env()

    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not api_key:
        raise ValueError(
            "Missing GOOGLE_API_KEY. Copy .env.example to .env and set GOOGLE_API_KEY."
        )

    model_name = os.getenv("MODEL", "").strip()
    if not model_name:
        raise ValueError(
            "Missing MODEL. Set MODEL in .env (for example: google_genai:gemini-3.1-flash-lite)."
        )

    rpm = _parse_requests_per_minute()
    bucket_size = min(max(1, int(rpm)), 3)
    rate_limiter = InMemoryRateLimiter(
        requests_per_second=rpm / 60.0,
        check_every_n_seconds=0.1,
        max_bucket_size=bucket_size,
    )
    # Pre-warm a 3-call burst so single user turns with tool calls don't sleep 10s per step.
    rate_limiter.available_tokens = float(bucket_size)
    rate_limiter.last = time.monotonic()

    return init_chat_model(
        model_name,
        api_key=api_key,
        max_retries=DEFAULT_MAX_RETRIES,
        rate_limiter=rate_limiter,
    )


def main() -> int:
    """Make one real call to the configured model and print its reply (S5)."""
    try:
        model = get_model()
        response = model.invoke("Reply with one short line confirming you are online.")
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"Model check failed: {exc}", file=sys.stderr)
        return 1

    text = getattr(response, "text", None) or str(response.content)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
