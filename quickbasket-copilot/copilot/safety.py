"""Personal-data masking and safety helpers for QuickBasket Support Copilot."""

from __future__ import annotations

import re

EMAIL_REGEX = r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
CNIC_REGEX = r"(?<!\d)\d{5}-\d{7}-\d(?!\d)"
CARD_REGEX = r"(?<!\d)(?:\d{4}[\s-]?){3}\d{4}(?!\d)"
PHONE_REGEX = r"(?<!\d)(?:\+92[\s-]?3\d{2}|03\d{2})[\s-]?\d{3}[\s-]?\d{4}(?!\d)"

_PII_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(EMAIL_REGEX), "[EMAIL]"),
    (re.compile(CNIC_REGEX), "[CNIC]"),
    (re.compile(CARD_REGEX), "[CARD]"),
    (re.compile(PHONE_REGEX), "[PHONE]"),
)


def mask_pii(text: str) -> str:
    """Replace emails, CNICs, 16-digit cards, and Pakistani phone numbers with labels."""
    if not text:
        return text
    masked = text
    for pattern, label in _PII_PATTERNS:
        masked = pattern.sub(label, masked)
    return masked
