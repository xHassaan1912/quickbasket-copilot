"""SQLite-backed TicketDesk, handover detection, and refund ticket review helpers (Feature 6)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3
from typing import Any

from copilot.safety import mask_pii
from copilot.store import Store, normalize_order_id
from copilot.triage import _LEGAL_PUBLIC_PATTERN, _SAFETY_PATTERN

REASONS: dict[str, str] = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}

STATUSES: tuple[str, ...] = (
    "open",
    "in_progress",
    "waiting_on_customer",
    "resolved",
    "closed",
)

MOVES: dict[str, set[str]] = {
    "open": {"in_progress", "waiting_on_customer", "resolved"},
    "in_progress": {"waiting_on_customer", "resolved"},
    "waiting_on_customer": {"in_progress", "resolved"},
    "resolved": {"closed", "in_progress"},
    "closed": set(),
}

_PRIORITY_RANK: dict[str, int] = {
    "urgent": 0,
    "high": 1,
    "normal": 2,
    "low": 3,
}

_ALLOWED_CATEGORIES: frozenset[str] = frozenset(
    {"order_status", "refund", "delivery_problem", "product_question", "complaint", "other"}
)

_MAX_SUMMARY_LEN = 200
_MAX_CHAT_SUMMARY_LEN = 500

_HUMAN_PHRASES: tuple[str, ...] = (
    "human",
    "real person",
    "talk to someone",
    "talk to a person",
    "customer care",
    "manager",
    "agent se baat",
    "insaan se baat",
    "kisi se baat",
    "banday se baat",
)

_HUMAN_PATTERN = re.compile(
    r"\b(?:"
    + "|".join(r"\s+".join(re.escape(part) for part in phrase.split()) for phrase in _HUMAN_PHRASES)
    + r")\b",
    re.IGNORECASE,
)


def _utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def higher_priority(first: str, second: str | None) -> str:
    """Return the higher-urgency priority between two priority names."""
    p1 = first.strip().lower() if isinstance(first, str) else "normal"
    if p1 not in _PRIORITY_RANK:
        p1 = "normal"
    if not isinstance(second, str):
        return p1
    p2 = second.strip().lower()
    if p2 not in _PRIORITY_RANK:
        return p1
    return p1 if _PRIORITY_RANK[p1] <= _PRIORITY_RANK[p2] else p2


def detect_handover(text: str) -> str | None:
    """Detect handover triggers in strict priority order: safety -> legal -> asked_for_human."""
    if not isinstance(text, str) or not text.strip():
        return None
    if _SAFETY_PATTERN.search(text):
        return "safety"
    if _LEGAL_PUBLIC_PATTERN.search(text):
        return "legal"
    if _HUMAN_PATTERN.search(text):
        return "asked_for_human"
    return None


def _row_to_ticket(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a SQLite row into the canonical T2 ticket dictionary."""
    return {
        "ticket_id": str(row["ticket_id"]),
        "customer_id": str(row["customer_id"]),
        "order_id": row["order_id"],
        "category": str(row["category"]),
        "priority": str(row["priority"]),
        "status": str(row["status"]),
        "reason": str(row["reason"]),
        "summary": str(row["summary"]),
        "chat_summary": str(row["chat_summary"]),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
        "staff_reply": str(row["staff_reply"]),
        "internal_note": str(row["internal_note"]),
        "sku": row["sku"],
        "amount": int(row["amount"]) if row["amount"] is not None else None,
        "refund_reason": row["refund_reason"],
    }


class TicketDesk:
    """SQLite-backed customer support ticket desk (T1-T3, T6-T7, T10-T11)."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        """Initialize the SQLite database and create the tickets table if needed."""
        self._db_path = str(db_path)
        self._mem_conn: sqlite3.Connection | None = None
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        """Open a SQLite connection (reusing a single connection for :memory:)."""
        if self._db_path == ":memory:":
            if self._mem_conn is None:
                self._mem_conn = sqlite3.connect(":memory:", check_same_thread=False)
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
        """Create the tickets table when it does not already exist."""
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS tickets (
                        seq INTEGER PRIMARY KEY AUTOINCREMENT,
                        ticket_id TEXT NOT NULL UNIQUE,
                        customer_id TEXT NOT NULL,
                        order_id TEXT,
                        category TEXT NOT NULL,
                        priority TEXT NOT NULL,
                        status TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        summary TEXT NOT NULL,
                        chat_summary TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        staff_reply TEXT NOT NULL DEFAULT '',
                        internal_note TEXT NOT NULL DEFAULT '',
                        sku TEXT,
                        amount INTEGER,
                        refund_reason TEXT
                    )
                    """
                )
        finally:
            self._close_if_file(conn)

    def create(
        self,
        customer_id: str,
        reason: str,
        summary: str,
        category: str = "other",
        priority: str | None = None,
        order_id: str | None = None,
        chat_summary: str = "",
        refund: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a ticket or append to an existing open ticket for the same order/reason (T2, T6, T7)."""
        if not isinstance(customer_id, str) or not customer_id.strip():
            return {"ok": False, "error": "Customer ID is required."}
        cid = customer_id.strip().upper()

        cleaned_reason = reason.strip().lower() if isinstance(reason, str) else ""
        if cleaned_reason not in REASONS:
            return {"ok": False, "error": f"Invalid ticket reason '{reason}'."}

        if not isinstance(summary, str):
            return {"ok": False, "error": "Ticket summary must be text."}
        cleaned_summary = " ".join(summary.split())
        if not cleaned_summary or len(cleaned_summary) > _MAX_SUMMARY_LEN:
            return {
                "ok": False,
                "error": f"Ticket summary must be 1 to {_MAX_SUMMARY_LEN} characters.",
            }

        cleaned_category = category.strip().lower() if isinstance(category, str) else "other"
        if cleaned_category not in _ALLOWED_CATEGORIES:
            cleaned_category = "other"

        final_priority = higher_priority(REASONS[cleaned_reason], priority)

        normalized_order: str | None = None
        if isinstance(order_id, str) and order_id.strip():
            normalized_order = normalize_order_id(order_id) or order_id.strip().upper()

        masked_chat = mask_pii(str(chat_summary or ""))[:_MAX_CHAT_SUMMARY_LEN]

        sku: str | None = None
        amount: int | None = None
        refund_reason: str | None = None
        if isinstance(refund, dict):
            if refund.get("sku") is not None:
                sku = str(refund["sku"]).strip().upper()
            if refund.get("amount") is not None:
                amount = int(refund["amount"])
            if refund.get("refund_reason") is not None:
                refund_reason = str(refund["refund_reason"]).strip().lower()

        now = _utc_now_iso()
        conn = self._connect()
        try:
            with conn:
                # T7: Check for existing open ticket by (customer_id, order_id) or (customer_id, reason)
                if normalized_order is not None:
                    existing_row = conn.execute(
                        """
                        SELECT ticket_id, status, priority, internal_note
                        FROM tickets
                        WHERE customer_id = ?
                          AND order_id = ?
                          AND status NOT IN ('resolved', 'closed')
                        ORDER BY seq ASC
                        LIMIT 1
                        """,
                        (cid, normalized_order),
                    ).fetchone()
                else:
                    existing_row = conn.execute(
                        """
                        SELECT ticket_id, status, priority, internal_note
                        FROM tickets
                        WHERE customer_id = ?
                          AND order_id IS NULL
                          AND reason = ?
                          AND status NOT IN ('resolved', 'closed')
                        ORDER BY seq ASC
                        LIMIT 1
                        """,
                        (cid, cleaned_reason),
                    ).fetchone()

                if existing_row is not None:
                    existing_id = str(existing_row["ticket_id"])
                    existing_status = str(existing_row["status"])
                    merged_priority = higher_priority(str(existing_row["priority"]), final_priority)
                    note_addition = f"[{cleaned_reason}] {cleaned_summary}"
                    prev_note = str(existing_row["internal_note"] or "")
                    new_note = f"{prev_note}\n{note_addition}".strip() if prev_note else note_addition
                    conn.execute(
                        """
                        UPDATE tickets
                        SET internal_note = ?, priority = ?, updated_at = ?
                        WHERE ticket_id = ?
                        """,
                        (new_note, merged_priority, now, existing_id),
                    )
                    return {
                        "ok": True,
                        "ticket_id": existing_id,
                        "status": existing_status,
                        "existing": True,
                        "priority": merged_priority,
                    }

                count_row = conn.execute("SELECT COUNT(*) AS cnt FROM tickets").fetchone()
                next_num = int(count_row["cnt"]) + 1 if count_row is not None else 1
                ticket_id = f"T-{next_num:04d}"

                conn.execute(
                    """
                    INSERT INTO tickets (
                        ticket_id, customer_id, order_id, category, priority, status,
                        reason, summary, chat_summary, created_at, updated_at,
                        staff_reply, internal_note, sku, amount, refund_reason
                    )
                    VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, '', '', ?, ?, ?)
                    """,
                    (
                        ticket_id,
                        cid,
                        normalized_order,
                        cleaned_category,
                        final_priority,
                        cleaned_reason,
                        cleaned_summary,
                        masked_chat,
                        now,
                        now,
                        sku,
                        amount,
                        refund_reason,
                    ),
                )
                return {
                    "ok": True,
                    "ticket_id": ticket_id,
                    "status": "open",
                    "existing": False,
                    "priority": final_priority,
                }
        finally:
            self._close_if_file(conn)

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        """Return every T2 field for one ticket, or None if not found."""
        if not isinstance(ticket_id, str) or not ticket_id.strip():
            return None
        tid = ticket_id.strip().upper()
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ?",
                (tid,),
            ).fetchone()
            return _row_to_ticket(row) if row is not None else None
        finally:
            self._close_if_file(conn)

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        """Return only customer-safe ticket fields for one customer (T10)."""
        if not isinstance(customer_id, str) or not customer_id.strip():
            return []
        cid = customer_id.strip().upper()
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT ticket_id, status, summary, order_id, staff_reply
                FROM tickets
                WHERE customer_id = ?
                ORDER BY seq DESC
                """,
                (cid,),
            ).fetchall()
            return [
                {
                    "ticket_id": str(row["ticket_id"]),
                    "status": str(row["status"]),
                    "summary": str(row["summary"]),
                    "order_id": row["order_id"],
                    "staff_reply": str(row["staff_reply"]),
                }
                for row in rows
            ]
        finally:
            self._close_if_file(conn)

    def open_tickets(self) -> list[dict[str, Any]]:
        """Return all open tickets sorted urgent-first, then oldest-first (T11)."""
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT *
                FROM tickets
                WHERE status NOT IN ('resolved', 'closed')
                ORDER BY
                    CASE priority
                        WHEN 'urgent' THEN 0
                        WHEN 'high' THEN 1
                        WHEN 'normal' THEN 2
                        WHEN 'low' THEN 3
                        ELSE 4
                    END ASC,
                    created_at ASC,
                    seq ASC
                """
            ).fetchall()
            return [_row_to_ticket(row) for row in rows]
        finally:
            self._close_if_file(conn)

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        """Move a ticket to a new status when allowed by T3 transition rules."""
        if not isinstance(status, str) or status.strip().lower() not in STATUSES:
            return {"ok": False, "error": f"Invalid status '{status}'."}
        target = status.strip().lower()
        tid = ticket_id.strip().upper() if isinstance(ticket_id, str) else ""

        conn = self._connect()
        try:
            with conn:
                row = conn.execute(
                    "SELECT status FROM tickets WHERE ticket_id = ?",
                    (tid,),
                ).fetchone()
                if row is None:
                    return {"ok": False, "error": f"Ticket '{ticket_id}' not found."}
                current = str(row["status"])
                if target not in MOVES.get(current, set()):
                    return {
                        "ok": False,
                        "error": f"Cannot change status from '{current}' to '{target}'.",
                    }
                conn.execute(
                    "UPDATE tickets SET status = ?, updated_at = ? WHERE ticket_id = ?",
                    (target, _utc_now_iso(), tid),
                )
                return {"ok": True}
        finally:
            self._close_if_file(conn)

    def reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Save a staff reply and move status to waiting_on_customer (T11)."""
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "Reply text cannot be empty."}
        tid = ticket_id.strip().upper() if isinstance(ticket_id, str) else ""
        cleaned = text.strip()

        conn = self._connect()
        try:
            with conn:
                row = conn.execute(
                    "SELECT status FROM tickets WHERE ticket_id = ?",
                    (tid,),
                ).fetchone()
                if row is None:
                    return {"ok": False, "error": f"Ticket '{ticket_id}' not found."}
                if str(row["status"]) == "closed":
                    return {"ok": False, "error": "Cannot reply to a closed ticket."}
                conn.execute(
                    """
                    UPDATE tickets
                    SET staff_reply = ?, status = 'waiting_on_customer', updated_at = ?
                    WHERE ticket_id = ?
                    """,
                    (cleaned, _utc_now_iso(), tid),
                )
                return {"ok": True}
        finally:
            self._close_if_file(conn)

    def add_note(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Append a staff internal note to a ticket."""
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "Note text cannot be empty."}
        tid = ticket_id.strip().upper() if isinstance(ticket_id, str) else ""
        cleaned = text.strip()

        conn = self._connect()
        try:
            with conn:
                row = conn.execute(
                    "SELECT internal_note FROM tickets WHERE ticket_id = ?",
                    (tid,),
                ).fetchone()
                if row is None:
                    return {"ok": False, "error": f"Ticket '{ticket_id}' not found."}
                prev = str(row["internal_note"] or "")
                updated_note = f"{prev}\n{cleaned}".strip() if prev else cleaned
                conn.execute(
                    "UPDATE tickets SET internal_note = ?, updated_at = ? WHERE ticket_id = ?",
                    (updated_note, _utc_now_iso(), tid),
                )
                return {"ok": True}
        finally:
            self._close_if_file(conn)


def approve_refund_ticket(
    desk: TicketDesk,
    store: Store,
    ticket_id: str,
) -> dict[str, Any]:
    """Re-check all refund rules via store.issue_refund before paying and resolving (T11, R14)."""
    ticket = desk.get(ticket_id)
    if ticket is None:
        return {"ok": False, "error": f"Ticket '{ticket_id}' not found."}
    if ticket["status"] in {"resolved", "closed"}:
        return {"ok": False, "error": f"Ticket '{ticket['ticket_id']}' is already {ticket['status']}."}
    if not ticket.get("order_id") or not ticket.get("sku") or not ticket.get("refund_reason"):
        return {"ok": False, "error": f"Ticket '{ticket['ticket_id']}' is not a refund ticket."}

    paid = store.issue_refund(
        order_id=str(ticket["order_id"]),
        sku=str(ticket["sku"]),
        reason=str(ticket["refund_reason"]),
    )
    if not paid.get("ok"):
        return {"ok": False, "error": str(paid.get("error", "Refund is no longer eligible."))}

    refund_id = str(paid["refund_id"])
    amount = int(paid["amount"])
    desk.reply(
        ticket["ticket_id"],
        f"Your refund of Rs {amount} has been approved (Refund ID: {refund_id}).",
    )
    desk.set_status(ticket["ticket_id"], "resolved")
    return {"ok": True, "refund_id": refund_id, "amount": amount}


def reject_refund_ticket(
    desk: TicketDesk,
    ticket_id: str,
    reason: str,
) -> dict[str, Any]:
    """Reject a refund ticket with a staff reason and mark it resolved (T11)."""
    ticket = desk.get(ticket_id)
    if ticket is None:
        return {"ok": False, "error": f"Ticket '{ticket_id}' not found."}
    if ticket["status"] == "closed":
        return {"ok": False, "error": f"Ticket '{ticket['ticket_id']}' is already closed."}
    cleaned_reason = reason.strip() if isinstance(reason, str) else ""
    if not cleaned_reason:
        return {"ok": False, "error": "Rejection reason is required."}

    desk.reply(ticket["ticket_id"], f"Refund request rejected: {cleaned_reason}")
    if desk.get(ticket["ticket_id"])["status"] != "resolved":
        desk.set_status(ticket["ticket_id"], "resolved")
    return {"ok": True}
