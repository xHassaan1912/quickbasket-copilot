"""Unit tests for Feature 2 support chat agent and CLI chat loop (rules R24 to R29, L3, L5)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langchain.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.types import Command
import pytest

from copilot.store import Store
from tests.fakes import FakeChatModel, tool_call_reply

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
TODAY = "2026-12-21"


def _make_store() -> Store:
    """Return a fresh isolated Store pinned to 2026-12-21."""
    return Store(data_dir=DATA_DIR, today=TODAY)


def test_R24a_agent_exposes_exact_5_tools_and_delegates_to_store(tmp_path: Path) -> None:
    """R24-a: build_agent registers the exact 5 tools and delegates each to Store."""
    from copilot.agent import TOOL_NAMES, build_agent

    assert TOOL_NAMES == [
        "get_order",
        "find_products",
        "check_refund",
        "issue_refund",
        "create_ticket",
    ]

    store = _make_store()
    model = FakeChatModel(
        replies=[
            tool_call_reply("get_order", {"order_id": "qb1001"}),
            tool_call_reply("find_products", {"query": "led"}),
            tool_call_reply(
                "check_refund", {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"}
            ),
            tool_call_reply(
                "issue_refund", {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"}
            ),
            tool_call_reply(
                "create_ticket",
                {
                    "summary": "Customer called about late rider",
                    "category": "delivery_problem",
                    "priority": "normal",
                    "order_id": "QB-1005",
                },
            ),
            "All 5 tools completed.",
        ]
    )
    agent = build_agent(model=model, store=store, log_path=tmp_path / "copilot.jsonl")

    cfg = {"configurable": {"thread_id": "r24-thread"}}
    paused = agent.invoke(
        {"messages": [HumanMessage(content="Run all actions")]},
        config=cfg,
    )
    assert "__interrupt__" in paused

    result = agent.invoke(
        Command(resume={"decisions": [{"type": "approve"}]}),
        config=cfg,
    )

    bound_names = [getattr(t, "name", "") for t in model.bound_tools]
    assert bound_names == TOOL_NAMES

    tool_messages = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert len(tool_messages) == 5
    assert "QB-1001" in str(tool_messages[0].content)
    assert "LED bulbs" in str(tool_messages[1].content)
    assert "520" in str(tool_messages[2].content)
    assert "RF-0001" in str(tool_messages[3].content)
    assert "T-0001" in str(tool_messages[4].content)
    assert len(store.list_refunds()) == 1
    assert len(store.list_tickets()) == 1


def test_R25a_system_prompt_includes_policies_date_and_behavior_rules(tmp_path: Path) -> None:
    """R25-a: System prompt includes data/policies.md, store date, and core behavior rules."""
    from copilot.agent import build_agent

    store = _make_store()
    model = FakeChatModel(replies=["Your order QB-1005 is out for delivery."])
    agent = build_agent(model=model, store=store, log_path=tmp_path / "copilot.jsonl")

    agent.invoke(
        {"messages": [HumanMessage(content="Where is my order qb1005?")]},
        config={"configurable": {"thread_id": "r25-thread"}},
    )

    first_call_messages = model.calls[0]
    system_messages = [m for m in first_call_messages if isinstance(m, SystemMessage)]
    assert system_messages, "Expected a SystemMessage in the first model call"
    prompt_text = str(system_messages[0].content)

    assert "Rs 150" in prompt_text
    assert "9:00 AM to 9:00 PM" in prompt_text
    assert "2026-12-21" in prompt_text
    assert "QuickBasket" in prompt_text
    assert "Roman Urdu" in prompt_text or "Urdu" in prompt_text
    assert "ticket" in prompt_text.lower()


def test_R26a_same_thread_remembers_earlier_messages(tmp_path: Path) -> None:
    """R26-a: Two turns with the same thread_id preserve earlier conversation history."""
    from copilot.agent import build_agent

    store = _make_store()
    model = FakeChatModel(
        replies=[
            "Order QB-1005 is out for delivery.",
            "Order QB-1005 contains Cooking oil and Bananas.",
        ]
    )
    agent = build_agent(model=model, store=store, log_path=tmp_path / "copilot.jsonl")
    cfg = {"configurable": {"thread_id": "thread-1"}}

    agent.invoke({"messages": [HumanMessage(content="Where is my order qb1005?")]}, config=cfg)
    agent.invoke({"messages": [HumanMessage(content="And what was in it?")]}, config=cfg)

    second_call_texts = [str(m.content) for m in model.calls[1]]
    assert any("qb1005" in t for t in second_call_texts)
    assert any("And what was in it?" in t for t in second_call_texts)


def test_R26b_different_threads_share_nothing(tmp_path: Path) -> None:
    """R26-b: A fresh thread_id receives none of the messages from another thread."""
    from copilot.agent import build_agent

    store = _make_store()
    model = FakeChatModel(
        replies=[
            "Order QB-1005 is out for delivery.",
            "Could you please share your order ID?",
        ]
    )
    agent = build_agent(model=model, store=store, log_path=tmp_path / "copilot.jsonl")

    agent.invoke(
        {"messages": [HumanMessage(content="Where is my order qb1005?")]},
        config={"configurable": {"thread_id": "thread-1"}},
    )
    agent.invoke(
        {"messages": [HumanMessage(content="What was my order number?")]},
        config={"configurable": {"thread_id": "thread-2"}},
    )

    thread_2_texts = [str(m.content) for m in model.calls[1]]
    assert not any("qb1005" in t for t in thread_2_texts)


def test_R27a_cli_chat_shows_tool_steps_prints_final_reply_and_handles_new_exit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """R27-a: Terminal chat shows tool steps, prints final reply at end, supports new & exit."""
    from copilot.agent import build_agent
    from copilot.cli import run_chat_loop

    store = _make_store()
    model = FakeChatModel(
        replies=[
            tool_call_reply("get_order", {"order_id": "qb1005"}),
            "Order QB-1005 is out for delivery.",
            "I do not have an order ID in this new chat yet.",
        ]
    )
    log_path = tmp_path / "copilot.jsonl"
    agent = build_agent(model=model, store=store, log_path=log_path)

    inputs = iter(["Where is my order qb1005?", "new", "What was my order number?", "exit"])
    run_chat_loop(agent=agent, input_fn=lambda _prompt: next(inputs))

    output = capsys.readouterr().out
    assert "get_order" in output
    assert "Order QB-1005 is out for delivery." in output
    assert output.index("get_order") < output.index("Order QB-1005 is out for delivery.")
    assert "I do not have an order ID in this new chat yet." in output

    # Verify 'new' switched to a different thread_id in logs
    log_lines = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    in_threads = [entry["thread_id"] for entry in log_lines if entry["event"] == "message_in"]
    assert len(in_threads) == 2
    assert in_threads[0] != in_threads[1]


def test_R28a_broken_tool_logs_error_and_does_not_crash_chat(tmp_path: Path) -> None:
    """R28-a: A raising tool is caught, logged as tool_call(ok=False)+error, and chat continues."""
    from copilot.agent import build_agent

    class BrokenStore(Store):
        def get_order(self, order_id: str) -> dict[str, Any] | None:
            raise RuntimeError("Database connection dropped")

    store = BrokenStore(data_dir=DATA_DIR, today=TODAY)
    model = FakeChatModel(
        replies=[
            tool_call_reply("get_order", {"order_id": "QB-1001"}),
            "Sorry, I ran into a problem looking that up. Would you like me to open a ticket?",
        ]
    )
    log_path = tmp_path / "copilot.jsonl"
    agent = build_agent(model=model, store=store, log_path=log_path)

    result = agent.invoke(
        {"messages": [HumanMessage(content="Check QB-1001")]},
        config={"configurable": {"thread_id": "broken-thread"}},
    )

    final_reply = str(result["messages"][-1].content)
    assert "ticket" in final_reply.lower()

    entries = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    tool_entries = [e for e in entries if e["event"] == "tool_call"]
    error_entries = [e for e in entries if e["event"] == "error"]
    assert len(tool_entries) == 1
    assert tool_entries[0]["tool"] == "get_order"
    assert tool_entries[0]["ok"] is False
    assert len(error_entries) == 1
    assert error_entries[0]["level"] == "ERROR"


def test_R29a_build_agent_runs_offline_with_passed_in_fake_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R29-a: build_agent never reads GOOGLE_API_KEY or creates a real model."""
    from copilot.agent import build_agent

    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("MODEL", raising=False)

    store = _make_store()
    model = FakeChatModel(replies=["Hello from offline fake model."])
    agent = build_agent(model=model, store=store, log_path=tmp_path / "copilot.jsonl")

    result = agent.invoke(
        {"messages": [HumanMessage(content="Hi")]},
        config={"configurable": {"thread_id": "offline-thread"}},
    )
    assert "Hello from offline fake model." in str(result["messages"][-1].content)


def test_L3a_L5a_agent_logs_message_in_tool_call_with_timing_and_message_out(
    tmp_path: Path,
) -> None:
    """L3-a & L5-a: Agent logs message_in, tool_call (tool/args/ok/ms), and message_out with thread_id."""
    from copilot.agent import build_agent

    store = _make_store()
    model = FakeChatModel(
        replies=[
            tool_call_reply("get_order", {"order_id": "qb1005"}),
            "Your order QB-1005 is out for delivery.",
        ]
    )
    log_path = tmp_path / "copilot.jsonl"
    agent = build_agent(model=model, store=store, log_path=log_path)

    agent.invoke(
        {"messages": [HumanMessage(content="My number is 0300-1234567, check qb1005")]},
        config={"configurable": {"thread_id": "log-thread-1"}},
    )

    raw_text = log_path.read_text(encoding="utf-8")
    assert "0300-1234567" not in raw_text

    entries = [json.loads(line) for line in raw_text.splitlines()]
    events = [e["event"] for e in entries]
    assert events == ["message_in", "tool_call", "message_out"]
    assert all(e["thread_id"] == "log-thread-1" for e in entries)

    msg_in, tool_evt, msg_out = entries
    assert "[PHONE]" in msg_in["text"]
    assert msg_in["chars"] == len("My number is 0300-1234567, check qb1005")
    assert tool_evt["tool"] == "get_order"
    assert tool_evt["args"] == {"order_id": "qb1005"}
    assert tool_evt["ok"] is True
    assert isinstance(tool_evt["ms"], (int, float)) and tool_evt["ms"] >= 0
    assert "QB-1005" in msg_out["text"]
