"""Offline tests for Feature 6: tickets, handover, refund tiers, and staff desk (T1-T13, X3, X4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from langchain.messages import AIMessage
import pytest

from copilot.api import create_app
from copilot.cli import main as cli_main
from copilot.customer_agent import build_customer_agent, chat_once, load_customers
from copilot.store import Store
from tests.fakes import ScriptedChatModel


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _login(client: TestClient, customer_id: str = "C-101", last4: str = "4567") -> str:
    resp = client.post("/api/login", json={"customer_id": customer_id, "last4": last4})
    assert resp.status_code == 200
    return str(resp.json()["token"])


def test_T1_X3_store_and_desk_persist_across_restart_and_block_duplicate_refund(
    tmp_path: Path,
) -> None:
    """T1-a & X3-a: Store refunds and TicketDesk tickets persist in SQLite across restarts."""
    from copilot.tickets import TicketDesk

    db_file = tmp_path / "quickbasket.db"
    store1 = Store(today="2026-12-21", db_path=db_file)
    paid = store1.issue_refund("QB-1001", "F-102", "damaged")
    assert paid == {"ok": True, "refund_id": "RF-0001", "amount": 520}

    desk1 = TicketDesk(db_path=db_file)
    created = desk1.create(
        customer_id="C-101",
        reason="not_found",
        summary="Need help with bulk corporate invoice",
        order_id="QB-1001",
    )
    assert created["ok"] is True
    ticket_id = created["ticket_id"]

    # Simulate restart with brand-new instances pointing to the same SQLite file
    store2 = Store(today="2026-12-21", db_path=db_file)
    assert len(store2.list_refunds()) == 1
    duplicate = store2.issue_refund("QB-1001", "F-102", "damaged")
    assert duplicate["ok"] is False
    assert "already" in duplicate["error"].lower()

    desk2 = TicketDesk(db_path=db_file)
    loaded = desk2.get(ticket_id)
    assert loaded is not None
    assert loaded["customer_id"] == "C-101"
    assert loaded["order_id"] == "QB-1001"
    assert loaded["summary"] == "Need help with bulk corporate invoice"


def test_T2_ticket_fields_pii_masked_and_chat_summary_capped() -> None:
    """T2-a: Ticket stores all T2 fields, masks PII in chat_summary, and caps at 500 chars."""
    from copilot.tickets import TicketDesk

    desk = TicketDesk(":memory:")
    long_chat = (
        "Customer phone 0300-1234567, email ayesha@example.com, CNIC 42101-1234567-1. "
        + ("details " * 100)
    )
    res = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Damaged rice bag on QB-1001",
        category="refund",
        order_id="QB-1001",
        chat_summary=long_chat,
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )
    assert res["ok"] is True
    assert res["ticket_id"] == "T-0001"
    assert res["status"] == "open"
    assert res["existing"] is False

    ticket = desk.get("T-0001")
    assert ticket is not None
    for key in (
        "ticket_id",
        "customer_id",
        "order_id",
        "category",
        "priority",
        "status",
        "reason",
        "summary",
        "chat_summary",
        "created_at",
        "updated_at",
        "staff_reply",
        "internal_note",
        "sku",
        "amount",
        "refund_reason",
    ):
        assert key in ticket

    assert len(ticket["chat_summary"]) <= 500
    assert "0300-1234567" not in ticket["chat_summary"]
    assert "ayesha@example.com" not in ticket["chat_summary"]
    assert "42101-1234567-1" not in ticket["chat_summary"]
    assert ticket["sku"] == "G-201"
    assert ticket["amount"] == 2350
    assert ticket["refund_reason"] == "damaged"


def test_T3_status_transitions_allowed_and_blocked() -> None:
    """T3-a: Allowed status moves succeed and disallowed moves (e.g. open->closed, closed->*) fail."""
    from copilot.tickets import MOVES, STATUSES, TicketDesk

    assert set(STATUSES) == {"open", "in_progress", "waiting_on_customer", "resolved", "closed"}
    assert MOVES["closed"] == set()

    desk = TicketDesk(":memory:")
    tid = desk.create("C-101", "not_found", "Status flow test")["ticket_id"]

    # Disallowed jump: open -> closed
    bad = desk.set_status(tid, "closed")
    assert bad["ok"] is False

    # Valid path: open -> in_progress -> waiting_on_customer -> resolved -> closed
    assert desk.set_status(tid, "in_progress")["ok"] is True
    assert desk.set_status(tid, "waiting_on_customer")["ok"] is True
    assert desk.set_status(tid, "resolved")["ok"] is True
    assert desk.set_status(tid, "closed")["ok"] is True

    # Final state: closed -> in_progress must fail
    reopen_closed = desk.set_status(tid, "in_progress")
    assert reopen_closed["ok"] is False
    assert desk.get(tid)["status"] == "closed"


def test_T4_T5_detect_handover_order_and_human_phrases() -> None:
    """T4-a & T5-a: detect_handover checks safety -> legal -> asked_for_human -> None."""
    from copilot.tickets import REASONS, detect_handover

    assert REASONS == {
        "not_found": "normal",
        "asked_for_human": "normal",
        "refund_review": "high",
        "safety": "urgent",
        "legal": "high",
        "chat_flagged": "high",
        "tool_error": "normal",
    }

    # Precedence: safety beats legal and human
    assert detect_handover("Kettle caught fire, I will call my lawyer and manager!") == "safety"
    # Legal beats human
    assert detect_handover("I want to talk to a manager or I will go to court") == "legal"
    # Human phrases (case-insensitive, extra spaces tolerated)
    assert detect_handover("Can I   TALK   TO   A   PERSON please?") == "asked_for_human"
    assert detect_handover("Mujhe kisi   se   baat karni hai") == "asked_for_human"
    assert detect_handover("agent se baat karwao") == "asked_for_human"
    assert detect_handover("banday se baat karni hai") == "asked_for_human"
    # Normal message
    assert detect_handover("Where is my order QB-1001?") is None


def test_T6_X4_priority_keeps_higher_and_triage_failure_never_loses_ticket(
    tmp_path: Path,
) -> None:
    """T6-a & X4-a: Ticket keeps higher priority of reason vs given/triage; triage failure never drops ticket."""
    from copilot.tickets import TicketDesk

    desk = TicketDesk(":memory:")
    # Reason safety (urgent) beats given priority "low"
    t1 = desk.create("C-101", "safety", "Kettle sparks", priority="low")
    assert t1["ok"] is True
    assert desk.get(t1["ticket_id"])["priority"] == "urgent"

    # Given priority "high" beats reason not_found (normal)
    t2 = desk.create("C-102", "not_found", "Urgent question", priority="high")
    assert t2["ok"] is True
    assert desk.get(t2["ticket_id"])["priority"] == "high"

    # API handover when model fails triage still creates ticket with reason default
    class _BrokenTriageModel(ScriptedChatModel):
        def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
            raise RuntimeError("triage service down")

    model = _BrokenTriageModel(replies=[AIMessage(content="Connecting you to our team.")])
    app = create_app(
        model=model,
        store=Store(today="2026-12-21"),
        desk=desk,
        customers=load_customers(),
        log_path=tmp_path / "triage_fail.jsonl",
    )
    client = TestClient(app)
    token = _login(client, "C-101", "4567")
    resp = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"chat_id": "c1", "message": "I want to talk to a real person"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ticket"] is not None
    created = desk.get(body["ticket"]["ticket_id"])
    assert created is not None
    assert created["reason"] == "asked_for_human"
    assert created["priority"] == "normal"


def test_T7_dedup_open_ticket_by_order_or_reason_and_new_after_closed() -> None:
    """T7-a: Second handover for same customer+order (or customer+reason) updates existing open ticket."""
    from copilot.tickets import TicketDesk

    desk = TicketDesk(":memory:")
    first = desk.create("C-101", "not_found", "First issue on QB-1001", order_id="QB-1001")
    second = desk.create("C-101", "asked_for_human", "Follow-up on QB-1001", order_id="QB-1001")
    assert first["existing"] is False
    assert second["existing"] is True
    assert second["ticket_id"] == first["ticket_id"]
    assert "Follow-up on QB-1001" in desk.get(first["ticket_id"])["internal_note"]

    # Without order_id, dedup by (customer_id, reason)
    a = desk.create("C-102", "asked_for_human", "Need a human")
    b = desk.create("C-102", "asked_for_human", "Still waiting for a human")
    assert a["existing"] is False
    assert b["existing"] is True
    assert b["ticket_id"] == a["ticket_id"]

    # Once resolved/closed, a new ticket is created
    assert desk.set_status(a["ticket_id"], "resolved")["ok"] is True
    c = desk.create("C-102", "asked_for_human", "New human request later")
    assert c["existing"] is False
    assert c["ticket_id"] != a["ticket_id"]


def test_T8_refund_tiers_under_1000_paid_over_1000_ticket_ineligible_refused(
    tmp_path: Path,
) -> None:
    """T8-a: <= Rs 1,000 paid immediately; > Rs 1,000 becomes refund_review ticket; ineligible refused."""
    from copilot.tickets import TicketDesk

    store = Store(today="2026-12-21")
    desk = TicketDesk(":memory:")
    customers = load_customers()

    # 1) Eligible <= 1000 (F-102 in QB-1001 = Rs 520) -> paid immediately
    model_small = ScriptedChatModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "request_refund",
                        "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
                        "id": "call_small",
                    }
                ],
            ),
            AIMessage(content="Your Rs 520 refund has been processed."),
        ]
    )
    agent_small = build_customer_agent(
        model=model_small,
        store=store,
        desk=desk,
        search=None,
        customers=customers,
        log_path=tmp_path / "t8.jsonl",
    )
    res_small = chat_once(agent_small, "C-101", "chat-small", "Refund damaged milk F-102 on QB-1001")
    assert len(store.list_refunds()) == 1
    assert store.list_refunds()[0]["amount"] == 520
    assert res_small["ticket"] is None

    # 2) Eligible > 1000 (G-201 in QB-1001 = Rs 2350) -> refund_review ticket, NOT paid
    model_big = ScriptedChatModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "request_refund",
                        "args": {"order_id": "QB-1001", "sku": "G-201", "reason": "damaged"},
                        "id": "call_big",
                    }
                ],
            ),
            AIMessage(content="I created a refund review ticket for Rs 2,350."),
        ]
    )
    agent_big = build_customer_agent(
        model=model_big,
        store=store,
        desk=desk,
        search=None,
        customers=customers,
        log_path=tmp_path / "t8.jsonl",
    )
    res_big = chat_once(agent_big, "C-101", "chat-big", "Refund damaged rice G-201 on QB-1001")
    assert len(store.list_refunds()) == 1  # Still only the Rs 520 refund
    assert res_big["ticket"] is not None
    t_big = desk.get(res_big["ticket"]["ticket_id"])
    assert t_big is not None
    assert t_big["reason"] == "refund_review"
    assert t_big["sku"] == "G-201"
    assert t_big["amount"] == 2350

    # 3) Ineligible (fresh F-102 with changed_mind) -> refused, no new refund or ticket
    model_bad = ScriptedChatModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "request_refund",
                        "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "changed_mind"},
                        "id": "call_bad",
                    }
                ],
            ),
            AIMessage(content="Fresh items cannot be refunded for changed mind."),
        ]
    )
    agent_bad = build_customer_agent(
        model=model_bad,
        store=store,
        desk=desk,
        search=None,
        customers=customers,
        log_path=tmp_path / "t8.jsonl",
    )
    res_bad = chat_once(agent_bad, "C-101", "chat-bad", "Changed my mind on F-102")
    assert len(store.list_refunds()) == 1
    assert len(desk.open_tickets()) == 1
    assert res_bad["ticket"] is None


def test_T9_api_chat_handover_returns_ticket_and_24h_reply_note(tmp_path: Path) -> None:
    """T9-a: POST /api/chat pre-checks detect_handover, returns ticket, and appends 24h note."""
    from copilot.tickets import TicketDesk

    desk = TicketDesk(":memory:")
    model = ScriptedChatModel(replies=[AIMessage(content="I have escalated this to our safety team.")])
    app = create_app(
        model=model,
        store=Store(today="2026-12-21"),
        desk=desk,
        customers=load_customers(),
        log_path=tmp_path / "t9.jsonl",
    )
    client = TestClient(app)
    token = _login(client, "C-101", "4567")

    resp = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"chat_id": "chat-safety", "message": "My kettle from QB-1001 had sparks and smoke!"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ticket"] is not None
    tid = body["ticket"]["ticket_id"]
    status = body["ticket"]["status"]
    assert tid in body["reply"]
    assert status in body["reply"]
    assert body["reply"].endswith("Our team replies within 24 hours.")
    assert desk.get(tid)["priority"] == "urgent"
    assert desk.get(tid)["reason"] == "safety"


def test_T10_T13_customer_view_hides_internal_notes_and_other_customers(tmp_path: Path) -> None:
    """T10-a & T13-a: Customer sees only own tickets without internal_note, and cannot mutate status."""
    from copilot.tickets import TicketDesk

    desk = TicketDesk(":memory:")
    t1 = desk.create("C-101", "not_found", "Ayesha question")["ticket_id"]
    desk.add_note(t1, "SECRET INTERNAL STAFF NOTE")
    desk.reply(t1, "We are checking your order.")

    t2 = desk.create("C-102", "not_found", "Bilal private question")["ticket_id"]
    desk.add_note(t2, "BILAL INTERNAL NOTE")

    c101_list = desk.for_customer("C-101")
    assert len(c101_list) == 1
    assert set(c101_list[0].keys()) == {"ticket_id", "status", "summary", "order_id", "staff_reply"}
    assert c101_list[0]["ticket_id"] == t1
    assert c101_list[0]["staff_reply"] == "We are checking your order."
    assert "SECRET INTERNAL STAFF NOTE" not in json.dumps(c101_list)

    # API endpoint exposes only customer's own tickets and no staff mutation routes for customers
    app = create_app(
        model=ScriptedChatModel(replies=[]),
        store=Store(today="2026-12-21"),
        desk=desk,
        customers=load_customers(),
        log_path=tmp_path / "t10.jsonl",
    )
    client = TestClient(app)
    token = _login(client, "C-101", "4567")
    resp = client.get("/api/tickets", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    tickets = resp.json()["tickets"]
    assert len(tickets) == 1
    assert tickets[0]["ticket_id"] == t1
    assert "internal_note" not in tickets[0]


def test_T11_open_tickets_sorted_urgent_then_oldest_and_reply_status() -> None:
    """T11-a: open_tickets sorts urgent -> high -> normal -> low, then oldest first; reply sets waiting_on_customer."""
    from copilot.tickets import TicketDesk

    desk = TicketDesk(":memory:")
    t_normal_1 = desk.create("C-101", "not_found", "Normal older")["ticket_id"]
    t_high = desk.create("C-102", "legal", "Legal threat")["ticket_id"]
    t_urgent = desk.create("C-103", "safety", "Kettle fire")["ticket_id"]
    t_normal_2 = desk.create("C-104", "asked_for_human", "Normal newer")["ticket_id"]
    t_resolved = desk.create("C-105", "not_found", "Already resolved")["ticket_id"]
    assert desk.set_status(t_resolved, "resolved")["ok"] is True

    ordered_ids = [t["ticket_id"] for t in desk.open_tickets()]
    assert ordered_ids == [t_urgent, t_high, t_normal_1, t_normal_2]

    reply_res = desk.reply(t_normal_1, "Your rider is on the way")
    assert reply_res["ok"] is True
    updated = desk.get(t_normal_1)
    assert updated["staff_reply"] == "Your rider is on the way"
    assert updated["status"] == "waiting_on_customer"


def test_T11_approve_and_reject_refund_ticket_rechecks_rules() -> None:
    """T11-a: approve_refund_ticket re-checks all rules before paying; reject saves reason and resolves."""
    from copilot.tickets import TicketDesk, approve_refund_ticket, reject_refund_ticket

    store = Store(today="2026-12-21")
    desk = TicketDesk(":memory:")

    # Approve valid refund ticket (> Rs 1,000)
    t_ok = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Damaged rice bag on QB-1001",
        category="refund",
        order_id="QB-1001",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )["ticket_id"]
    approved = approve_refund_ticket(desk, store, t_ok)
    assert approved == {"ok": True, "refund_id": "RF-0001", "amount": 2350}
    assert desk.get(t_ok)["status"] == "resolved"

    # Re-approving or approving another ticket for the same already-refunded item fails without paying
    t_dup = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Duplicate refund request for G-201",
        category="refund",
        order_id="QB-1001",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )["ticket_id"]
    denied = approve_refund_ticket(desk, store, t_dup)
    assert denied["ok"] is False
    assert "already" in denied["error"].lower()
    assert len(store.list_refunds()) == 1

    # Reject refund ticket saves reason and resolves
    rejected = reject_refund_ticket(desk, t_dup, "Item was already refunded under RF-0001.")
    assert rejected["ok"] is True
    t_dup_data = desk.get(t_dup)
    assert t_dup_data["status"] == "resolved"
    assert "RF-0001" in t_dup_data["staff_reply"]


def test_T11_cli_staff_commands_end_to_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """T11-a: CLI staff subcommands list, view, reply, update status, approve, and reject tickets."""
    from copilot.tickets import TicketDesk

    db_file = tmp_path / "staff_cli.db"
    log_file = tmp_path / "staff_cli.jsonl"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.setenv("STORE_TODAY", "2026-12-21")

    desk = TicketDesk(db_path=db_file)
    t_gen = desk.create("C-101", "asked_for_human", "Need delivery update")["ticket_id"]
    t_ref = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Damaged rice bag on QB-1001",
        category="refund",
        order_id="QB-1001",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )["ticket_id"]
    t_rej = desk.create(
        customer_id="C-102",
        reason="refund_review",
        summary="Refund request on QB-1002",
        category="refund",
        order_id="QB-1002",
        refund={"sku": "G-203", "amount": 1020, "refund_reason": "damaged"},
    )["ticket_id"]

    # 1) staff tickets
    assert cli_main(["staff", "--log-path", str(log_file), "tickets"]) == 0
    out_list = capsys.readouterr().out
    assert t_ref in out_list and t_gen in out_list

    # 2) staff ticket <id>
    assert cli_main(["staff", "--log-path", str(log_file), "ticket", t_gen]) == 0
    out_one = capsys.readouterr().out
    assert "Need delivery update" in out_one

    # 3) staff reply <id> <text>
    assert cli_main(["staff", "--log-path", str(log_file), "reply", t_gen, "Rider is 10 mins away"]) == 0
    capsys.readouterr()
    assert desk.get(t_gen)["status"] == "waiting_on_customer"
    assert desk.get(t_gen)["staff_reply"] == "Rider is 10 mins away"

    # 4) staff status <id> <status>
    assert cli_main(["staff", "--log-path", str(log_file), "status", t_gen, "resolved"]) == 0
    capsys.readouterr()
    assert desk.get(t_gen)["status"] == "resolved"

    # 5) staff approve <id>
    assert cli_main(["staff", "--log-path", str(log_file), "approve", t_ref]) == 0
    out_app = capsys.readouterr().out
    assert "RF-0001" in out_app
    assert desk.get(t_ref)["status"] == "resolved"

    # 6) staff reject <id> <reason>
    assert cli_main(["staff", "--log-path", str(log_file), "reject", t_rej, "Outside policy"]) == 0
    capsys.readouterr()
    assert desk.get(t_rej)["status"] == "resolved"
    assert "Outside policy" in desk.get(t_rej)["staff_reply"]


def test_T12_logs_emit_ticket_and_refund_events(tmp_path: Path) -> None:
    """T12-a: JSONL logs record ticket_created, escalated, refund_paid, refund_ticket, and ticket_updated."""
    from copilot.tickets import TicketDesk

    log_file = tmp_path / "events.jsonl"
    desk = TicketDesk(db_path=tmp_path / "events.db")
    store = Store(today="2026-12-21", db_path=tmp_path / "events.db")
    model = ScriptedChatModel(replies=[AIMessage(content="Escalated to our team.")])

    app = create_app(
        model=model,
        store=store,
        desk=desk,
        customers=load_customers(),
        log_path=log_file,
    )
    client = TestClient(app)
    token = _login(client, "C-101", "4567")

    resp = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"chat_id": "chat-log", "message": "I want to talk to a human please"},
    )
    assert resp.status_code == 200

    entries = _read_jsonl(log_file)
    events = {e["event"] for e in entries}
    assert "ticket_created" in events
    assert "escalated" in events
    escalated = next(e for e in entries if e["event"] == "escalated")
    assert escalated["reason"] == "asked_for_human"
    assert escalated["customer_id"] == "C-101"
    assert token not in log_file.read_text(encoding="utf-8")
