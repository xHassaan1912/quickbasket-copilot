"""Configuration, chat model, embeddings, and Pinecone vector client factory."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.rate_limiters import InMemoryRateLimiter
from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from pinecone import Pinecone

DEFAULT_STORE_TODAY = "2026-12-21"
DEFAULT_REQUESTS_PER_MINUTE = 6.0
DEFAULT_MAX_RETRIES = 3

DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_EMBEDDING_DIM = 768
DEFAULT_PINECONE_INDEX = "quickbasket-help"
DEFAULT_PINECONE_CLOUD = "aws"
DEFAULT_PINECONE_REGION = "us-east-1"
DEFAULT_MIN_SCORE = 0.6
DEFAULT_DB_PATH = "db/quickbasket.db"
DEFAULT_FRONTEND_ORIGIN = "http://localhost:3000"
DEFAULT_MAX_MESSAGES_PER_10_MIN = 20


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


def _parse_positive_int(env_name: str, default: int) -> int:
    """Parse a positive integer environment setting or return default."""
    raw = os.getenv(env_name, "").strip()
    if not raw:
        return default
    try:
        parsed = int(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {env_name} value {raw!r}. Must be a positive integer.") from exc
    if parsed <= 0:
        raise ValueError(f"{env_name} must be greater than 0.")
    return parsed


def _parse_min_score() -> float:
    """Parse MIN_SCORE from the environment and validate it is between 0 and 1."""
    raw = os.getenv("MIN_SCORE", "").strip()
    if not raw:
        return DEFAULT_MIN_SCORE
    try:
        score = float(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid MIN_SCORE value {raw!r}. Must be a number.") from exc
    if not (0.0 <= score <= 1.0):
        raise ValueError("MIN_SCORE must be between 0.0 and 1.0.")
    return score


def pinecone_settings() -> dict[str, Any]:
    """Return non-secret Pinecone and RAG settings read from .env / environment."""
    _load_env()
    return {
        "index_name": os.getenv("PINECONE_INDEX", "").strip() or DEFAULT_PINECONE_INDEX,
        "cloud": os.getenv("PINECONE_CLOUD", "").strip() or DEFAULT_PINECONE_CLOUD,
        "region": os.getenv("PINECONE_REGION", "").strip() or DEFAULT_PINECONE_REGION,
        "embedding_dim": _parse_positive_int("EMBEDDING_DIM", DEFAULT_EMBEDDING_DIM),
        "min_score": _parse_min_score(),
    }


def db_path() -> str:
    """Return the configured SQLite database path (for example 'db/quickbasket.db')."""
    _load_env()
    return os.getenv("DB_PATH", "").strip() or DEFAULT_DB_PATH


def frontend_origin() -> str:
    """Return the allowed browser origin for CORS (for example 'http://localhost:3000')."""
    _load_env()
    return os.getenv("FRONTEND_ORIGIN", "").strip() or DEFAULT_FRONTEND_ORIGIN


def max_messages_per_10_min() -> int:
    """Return the per-customer 10-minute chat rate limit (G15)."""
    _load_env()
    return _parse_positive_int("MAX_MESSAGES_PER_10_MIN", DEFAULT_MAX_MESSAGES_PER_10_MIN)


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


def get_embeddings() -> Embeddings:
    """Create the configured Gemini embedding model (768-dim, without task_type)."""
    _load_env()

    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not api_key:
        raise ValueError(
            "Missing GOOGLE_API_KEY. Copy .env.example to .env and set GOOGLE_API_KEY."
        )

    model_name = os.getenv("EMBEDDING_MODEL", "").strip() or DEFAULT_EMBEDDING_MODEL
    dim = _parse_positive_int("EMBEDDING_DIM", DEFAULT_EMBEDDING_DIM)

    return GoogleGenerativeAIEmbeddings(
        model=model_name,
        google_api_key=api_key,
        output_dimensionality=dim,
    )


def get_vector_client() -> Pinecone:
    """Create the configured Pinecone client using PINECONE_API_KEY from .env."""
    _load_env()

    api_key = os.getenv("PINECONE_API_KEY", "").strip()
    if not api_key:
        raise ValueError(
            "Missing PINECONE_API_KEY. Copy .env.example to .env and set PINECONE_API_KEY."
        )

    return Pinecone(api_key=api_key)


def _check_rag() -> int:
    """Check Gemini embeddings dimension and Pinecone connectivity (`copilot.config rag`)."""
    try:
        embeddings = get_embeddings()
        sample_vector = embeddings.embed_query("QuickBasket delivery charges")
        print(len(sample_vector))
        client = get_vector_client()
        client.list_indexes()
        print("Pinecone OK")
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"RAG check failed: {exc}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run live model check (`python -m copilot.config`) or RAG check (`... rag`)."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0].lower() == "rag":
        return _check_rag()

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
