"""Structured ticket triage and deterministic priority rules (Bonus 1: R19 to R23)."""

from __future__ import annotations

import re
from typing import Literal

from langchain.messages import HumanMessage, SystemMessage
from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel

from copilot.store import normalize_order_id

TriageCategory = Literal[
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
]
TriagePriority = Literal["low", "normal", "high", "urgent"]
TriageLanguage = Literal["english", "urdu", "roman_urdu", "mixed"]

_MAX_SUMMARY_CHARS = 120
_ORDER_ID_SEARCH_PATTERN = re.compile(r"(?<![A-Za-z0-9])#?qb[\s-]?\d{4}(?!\d)", re.IGNORECASE)

_SAFETY_WORDS: tuple[str, ...] = (
    "fire",
    "smoke",
    "spark",
    "sparks",
    "shock",
    "burn",
    "burnt",
    "poison",
    "poisoning",
    "vomit",
    "vomiting",
    "sick",
    "hospital",
    "aag",
    "dhuan",
    "dhuaan",
    "bimar",
    "bimaar",
    "ulti",
)
_LEGAL_PUBLIC_PHRASES: tuple[str, ...] = (
    "lawyer",
    "wakeel",
    "court",
    "police",
    "legal",
    "viral",
    "social media",
    "facebook",
    "tiktok",
)

_SAFETY_PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(w) for w in _SAFETY_WORDS) + r")\b",
    re.IGNORECASE,
)
_LEGAL_PUBLIC_PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(p) for p in _LEGAL_PUBLIC_PHRASES) + r")\b",
    re.IGNORECASE,
)

_TRIAGE_SYSTEM_PROMPT = (
    "You classify incoming QuickBasket customer support messages into a structured TicketTriage.\n"
    "Categories:\n"
    "- order_status: asking where an order is or requesting cancellation\n"
    "- refund: asking for money back or returning an item\n"
    "- delivery_problem: late delivery, missing parcel, rider delivery issue\n"
    "- product_question: asking if a product is in stock or its price\n"
    "- complaint: rude staff/rider, defective/unsafe item, legal or public threat\n"
    "- other: off-topic or anything that does not fit above\n"
    "Languages: english, urdu, roman_urdu, or mixed.\n"
    "Extract any QuickBasket order ID (QB-XXXX) if present, write a single-line summary "
    "(<= 120 chars), and set needs_human=True when human staff intervention is required."
)


class TicketTriage(BaseModel):
    """Structured triage classification for one customer message (R19)."""

    category: TriageCategory
    priority: TriagePriority
    language: TriageLanguage
    order_id: str | None = None
    summary: str
    needs_human: bool


def _extract_order_id_from_text(text: str) -> str | None:
    """Find and normalize the first QuickBasket order ID in free text (R20)."""
    if not isinstance(text, str):
        return None
    match = _ORDER_ID_SEARCH_PATTERN.search(text)
    if not match:
        return None
    return normalize_order_id(match.group(0))


def apply_priority_rules(triage: TicketTriage, text: str) -> TicketTriage:
    """Apply deterministic plain-Python R20-R23 rules and return a new TicketTriage."""
    order_id = normalize_order_id(triage.order_id) if triage.order_id else None
    if order_id is None:
        order_id = _extract_order_id_from_text(text)

    priority: TriagePriority = triage.priority
    needs_human = bool(triage.needs_human)

    message_text = text if isinstance(text, str) else ""
    if _SAFETY_PATTERN.search(message_text):
        priority = "urgent"
        needs_human = True
    elif _LEGAL_PUBLIC_PATTERN.search(message_text):
        if priority in {"low", "normal"}:
            priority = "high"
        needs_human = True

    cleaned_summary = " ".join(str(triage.summary).split())[:_MAX_SUMMARY_CHARS]

    return triage.model_copy(
        update={
            "order_id": order_id,
            "priority": priority,
            "needs_human": needs_human,
            "summary": cleaned_summary,
        }
    )


def triage_message(text: str, model: BaseChatModel) -> TicketTriage:
    """Classify one customer message via structured output once, then apply R20-R23 rules."""
    structured_model = model.with_structured_output(TicketTriage)
    raw = structured_model.invoke(
        [
            SystemMessage(content=_TRIAGE_SYSTEM_PROMPT),
            HumanMessage(content=text),
        ]
    )
    triage = raw if isinstance(raw, TicketTriage) else TicketTriage.model_validate(raw)
    return apply_priority_rules(triage, text)
