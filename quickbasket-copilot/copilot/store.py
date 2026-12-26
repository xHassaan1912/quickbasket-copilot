"""Store data access, order lookup, product search, refunds, and tickets."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii

_ORDER_ID_PATTERN = re.compile(r"^#?qb[\s-]?(\d{4})$", re.IGNORECASE)
_REASON_SEP_PATTERN = re.compile(r"[\s-]+")
_MAX_PRODUCT_RESULTS = 5
_ALLOWED_REFUND_REASONS: frozenset[str] = frozenset(
    {"damaged", "wrong_item", "missing", "expired", "not_working", "changed_mind"}
)
_CATEGORY_ALLOWED_REASONS: dict[str, frozenset[str]] = {
    "fresh": frozenset({"damaged", "wrong_item", "missing", "expired"}),
    "grocery": frozenset({"damaged", "wrong_item", "missing", "expired", "changed_mind"}),
    "household": frozenset({"damaged", "wrong_item", "missing", "changed_mind"}),
    "electronics": frozenset({"damaged", "wrong_item", "missing", "not_working"}),
}
_ALLOWED_TICKET_CATEGORIES: frozenset[str] = frozenset(
    {"order_status", "refund", "delivery_problem", "product_question", "complaint", "other"}
)
_ALLOWED_TICKET_PRIORITIES: frozenset[str] = frozenset({"low", "normal", "high", "urgent"})
_MAX_TICKET_SUMMARY_LEN = 200


def _normalize_reason(reason: str) -> str | None:
    """Normalize a refund reason string (case, spaces, dashes) or return None if invalid."""
    if not isinstance(reason, str):
        return None
    normalized = _REASON_SEP_PATTERN.sub("_", reason.strip().lower())
    if normalized not in _ALLOWED_REFUND_REASONS:
        return None
    return normalized


def normalize_order_id(text: str) -> str | None:
    """Normalize valid order IDs (for example 'qb1001', '#QB 1001') to 'QB-1001'."""
    if not isinstance(text, str):
        return None
    match = _ORDER_ID_PATTERN.match(text.strip())
    if not match:
        return None
    return f"QB-{match.group(1)}"


def _mask_order_phone(phone: str) -> str:
    """Show only the first 4 and last 2 digits of a customer phone number (R3)."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) >= 6:
        return f"{digits[:4]}-*****{digits[-2:]}"
    return mask_pii(phone)


def _resolve_data_dir(data_dir: str | Path) -> Path:
    """Resolve the store data directory without mutating any files on disk."""
    path = Path(data_dir)
    if path.exists():
        return path
    if data_dir == "data":
        fallback = Path(__file__).resolve().parent.parent / "data"
        if fallback.exists():
            return fallback
    return path


class Store:
    """Isolated QuickBasket store backed by read-only JSON catalog data and optional SQLite DB."""

    def __init__(
        self,
        data_dir: str | Path = "data",
        today: str | None = None,
        db_path: str | Path | None = None,
    ) -> None:
        """Load orders and products from data_dir and optionally persist refunds/tickets in SQLite."""
        resolved_dir = _resolve_data_dir(data_dir)
        orders_raw = json.loads((resolved_dir / "orders.json").read_text(encoding="utf-8"))
        products_raw = json.loads((resolved_dir / "products.json").read_text(encoding="utf-8"))

        self._today: date = date.fromisoformat(today if today is not None else store_today())
        self._products: list[dict[str, Any]] = [dict(product) for product in products_raw]
        self._products_by_sku: dict[str, dict[str, Any]] = {
            product["sku"].upper(): dict(product) for product in products_raw
        }
        self._orders_by_id: dict[str, dict[str, Any]] = {
            order["order_id"].upper(): dict(order) for order in orders_raw
        }

        self._db_path: str | None = str(db_path) if db_path is not None else None
        self._mem_conn: sqlite3.Connection | None = None
        self._refunds: list[dict[str, Any]] = []
        self._refunded_keys: set[tuple[str, str]] = set()
        self._tickets: list[dict[str, Any]] = []

        if self._db_path is not None:
            self._init_db()
            self._load_persisted_state()

    def _connect(self) -> sqlite3.Connection:
        """Return a SQLite connection for this store (reusing connection for :memory:)."""
        assert self._db_path is not None
        if self._db_path == ":memory:":
            if self._mem_conn is None:
                self._mem_conn = sqlite3.connect(":memory:")
                self._mem_conn.row_factory = sqlite3.Row
            return self._mem_conn
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _close_if_file(self, conn: sqlite3.Connection) -> None:
        """Close file-backed SQLite connections after each operation."""
        if self._db_path != ":memory:":
            conn.close()

    def _init_db(self) -> None:
        """Create SQLite tables for persisted refunds and Phase 1 tickets if missing."""
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS store_refunds (
                        seq INTEGER PRIMARY KEY AUTOINCREMENT,
                        refund_id TEXT NOT NULL UNIQUE,
                        order_id TEXT NOT NULL,
                        sku TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        amount INTEGER NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS store_tickets (
                        seq INTEGER PRIMARY KEY AUTOINCREMENT,
                        ticket_id TEXT NOT NULL UNIQUE,
                        summary TEXT NOT NULL,
                        category TEXT NOT NULL,
                        priority TEXT NOT NULL,
                        order_id TEXT
                    )
                    """
                )
        finally:
            self._close_if_file(conn)

    def _load_persisted_state(self) -> None:
        """Load persisted refunds and Phase 1 tickets from SQLite on startup (X3)."""
        conn = self._connect()
        try:
            refund_rows = conn.execute(
                "SELECT refund_id, order_id, sku, reason, amount FROM store_refunds ORDER BY seq ASC"
            ).fetchall()
            for row in refund_rows:
                entry = {
                    "refund_id": str(row["refund_id"]),
                    "order_id": str(row["order_id"]),
                    "sku": str(row["sku"]),
                    "reason": str(row["reason"]),
                    "amount": int(row["amount"]),
                }
                self._refunds.append(entry)
                self._refunded_keys.add((entry["order_id"], entry["sku"]))

            ticket_rows = conn.execute(
                "SELECT ticket_id, summary, category, priority, order_id "
                "FROM store_tickets ORDER BY seq ASC"
            ).fetchall()
            for row in ticket_rows:
                self._tickets.append(
                    {
                        "ticket_id": str(row["ticket_id"]),
                        "summary": str(row["summary"]),
                        "category": str(row["category"]),
                        "priority": str(row["priority"]),
                        "order_id": row["order_id"],
                    }
                )
        finally:
            self._close_if_file(conn)

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        """Look up an order by ID in any accepted form with masked phone and note."""
        normalized = normalize_order_id(order_id)
        if normalized is None:
            return None

        raw_order = self._orders_by_id.get(normalized)
        if raw_order is None:
            return None

        enriched_items: list[dict[str, Any]] = []
        for item in raw_order["items"]:
            sku = str(item["sku"]).upper()
            product = self._products_by_sku.get(sku, {})
            qty = int(item["qty"])
            price = int(item["price"])
            enriched_items.append(
                {
                    "sku": sku,
                    "name": str(product.get("name", sku)),
                    "category": str(product.get("category", "unknown")),
                    "qty": qty,
                    "price": price,
                    "line_total": qty * price,
                }
            )

        return {
            "order_id": str(raw_order["order_id"]),
            "customer_name": str(raw_order["customer_name"]),
            "phone": _mask_order_phone(str(raw_order["phone"])),
            "area": str(raw_order["area"]),
            "note": mask_pii(str(raw_order.get("note", ""))),
            "status": str(raw_order["status"]),
            "placed_on": raw_order["placed_on"],
            "delivered_on": raw_order["delivered_on"],
            "items": enriched_items,
            "delivery_fee": int(raw_order["delivery_fee"]),
            "total": int(raw_order["total"]),
        }

    def find_products(self, query: str) -> list[dict[str, Any]]:
        """Search products by partial name or SKU (case-insensitive, max 5 results)."""
        if not isinstance(query, str):
            return []
        needle = query.strip().lower()
        if not needle:
            return []

        matches: list[dict[str, Any]] = []
        for product in self._products:
            name = str(product["name"]).lower()
            sku = str(product["sku"]).lower()
            if needle in name or needle in sku:
                matches.append(
                    {
                        "sku": str(product["sku"]),
                        "name": str(product["name"]),
                        "category": str(product["category"]),
                        "price": int(product["price"]),
                        "in_stock": bool(product["in_stock"]),
                    }
                )
                if len(matches) >= _MAX_PRODUCT_RESULTS:
                    break
        return matches

    def check_refund(self, order_id: str, sku: str, reason: str) -> dict[str, Any]:
        """Check all refund rules (R7-R13) and return eligibility, amount, and message."""
        normalized_id = normalize_order_id(order_id)
        if normalized_id is None or normalized_id not in self._orders_by_id:
            return {"eligible": False, "amount": 0, "message": "Order not found."}

        raw_order = self._orders_by_id[normalized_id]
        status = str(raw_order["status"])
        delivered_on = raw_order.get("delivered_on")
        if status != "delivered" or not delivered_on:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Order {normalized_id} is {status}; only delivered orders can be refunded.",
            }

        if not isinstance(sku, str) or not sku.strip():
            return {"eligible": False, "amount": 0, "message": "Item SKU is required."}

        canonical_sku = sku.strip().upper()
        matched_item: dict[str, Any] | None = None
        for item in raw_order["items"]:
            if str(item["sku"]).upper() == canonical_sku:
                matched_item = item
                break
        if matched_item is None:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Item {canonical_sku} is not in order {normalized_id}.",
            }

        normalized_reason = _normalize_reason(reason)
        if normalized_reason is None:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Refund reason '{reason}' is not allowed.",
            }

        product = self._products_by_sku.get(canonical_sku, {})
        category = str(product.get("category", "")).lower()
        allowed_for_category = _CATEGORY_ALLOWED_REASONS.get(category, frozenset())
        if normalized_reason not in allowed_for_category:
            return {
                "eligible": False,
                "amount": 0,
                "message": (
                    f"Reason '{normalized_reason}' is not allowed for {category} items."
                ),
            }

        delivered_date = date.fromisoformat(str(delivered_on))
        days_since_delivery = (self._today - delivered_date).days
        if days_since_delivery < 0:
            return {
                "eligible": False,
                "amount": 0,
                "message": f"Order {normalized_id} delivery date is in the future.",
            }

        max_days = 1 if category == "fresh" else 7
        if days_since_delivery > max_days:
            return {
                "eligible": False,
                "amount": 0,
                "message": (
                    f"Refund window expired ({days_since_delivery} days since delivery; "
                    f"limit is {max_days} day(s) for {category})."
                ),
            }

        if (normalized_id, canonical_sku) in self._refunded_keys:
            return {
                "eligible": False,
                "amount": 0,
                "message": (
                    f"Item {canonical_sku} in order {normalized_id} has already been refunded."
                ),
            }

        amount = int(matched_item["qty"]) * int(matched_item["price"])
        return {
            "eligible": True,
            "amount": amount,
            "message": (
                f"Eligible for a refund of Rs {amount} for {canonical_sku} in {normalized_id}."
            ),
        }

    def issue_refund(self, order_id: str, sku: str, reason: str) -> dict[str, Any]:
        """Re-check all refund rules and record an approved refund with a sequential ID."""
        check = self.check_refund(order_id, sku, reason)
        if not check["eligible"]:
            return {"ok": False, "error": str(check["message"])}

        normalized_id = normalize_order_id(order_id)
        canonical_sku = sku.strip().upper()
        normalized_reason = _normalize_reason(reason)
        assert normalized_id is not None and normalized_reason is not None

        refund_id = f"RF-{len(self._refunds) + 1:04d}"
        amount = int(check["amount"])
        record = {
            "refund_id": refund_id,
            "order_id": normalized_id,
            "sku": canonical_sku,
            "reason": normalized_reason,
            "amount": amount,
        }
        if self._db_path is not None:
            conn = self._connect()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO store_refunds (refund_id, order_id, sku, reason, amount)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (refund_id, normalized_id, canonical_sku, normalized_reason, amount),
                    )
            finally:
                self._close_if_file(conn)

        self._refunds.append(record)
        self._refunded_keys.add((normalized_id, canonical_sku))
        return {"ok": True, "refund_id": refund_id, "amount": amount}

    def list_refunds(self) -> list[dict[str, Any]]:
        """Return copies of all refunds recorded in this store."""
        return [dict(refund) for refund in self._refunds]

    def create_ticket(
        self,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> dict[str, Any]:
        """Validate and record a support ticket with a sequential ID (R15-R17)."""
        if not isinstance(summary, str):
            return {"ok": False, "error": "Ticket summary must be text."}
        cleaned_summary = summary.strip()
        if not cleaned_summary or len(cleaned_summary) > _MAX_TICKET_SUMMARY_LEN:
            return {
                "ok": False,
                "error": f"Ticket summary must be 1 to {_MAX_TICKET_SUMMARY_LEN} characters.",
            }

        if not isinstance(category, str) or category.strip() not in _ALLOWED_TICKET_CATEGORIES:
            return {"ok": False, "error": f"Invalid ticket category '{category}'."}
        cleaned_category = category.strip()

        if not isinstance(priority, str) or priority.strip() not in _ALLOWED_TICKET_PRIORITIES:
            return {"ok": False, "error": f"Invalid ticket priority '{priority}'."}
        cleaned_priority = priority.strip()

        normalized_order_id: str | None = None
        if order_id is not None:
            normalized_order_id = normalize_order_id(order_id)
            if normalized_order_id is None or normalized_order_id not in self._orders_by_id:
                return {"ok": False, "error": f"Order '{order_id}' was not found."}

        ticket_id = f"T-{len(self._tickets) + 1:04d}"
        record = {
            "ticket_id": ticket_id,
            "summary": cleaned_summary,
            "category": cleaned_category,
            "priority": cleaned_priority,
            "order_id": normalized_order_id,
        }
        if self._db_path is not None:
            conn = self._connect()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO store_tickets (ticket_id, summary, category, priority, order_id)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            ticket_id,
                            cleaned_summary,
                            cleaned_category,
                            cleaned_priority,
                            normalized_order_id,
                        ),
                    )
            finally:
                self._close_if_file(conn)

        self._tickets.append(record)
        return {"ok": True, "ticket_id": ticket_id}

    def list_tickets(self) -> list[dict[str, Any]]:
        """Return copies of all tickets recorded in this store."""
        return [dict(ticket) for ticket in self._tickets]
