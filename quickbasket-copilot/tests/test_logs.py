"""Unit tests for Feature 2 logging and CLI log inspection (rules L1 to L8)."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path

import pytest


def test_L1a_log_event_creates_parent_dir_and_writes_jsonl(tmp_path: Path) -> None:
    """L1-a: log_event creates missing parent folders and appends valid JSON Lines."""
    from copilot.logs import log_event

    log_path = tmp_path / "nested" / "logs" / "copilot.jsonl"
    first = log_event(log_path, "message_in", thread_id="t1", text="Hello", chars=5)
    second = log_event(log_path, "message_out", thread_id="t1", text="Hi there")

    assert log_path.exists()
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0]) == first
    assert json.loads(lines[1]) == second


def test_L2a_log_line_includes_time_level_event_and_thread_id(tmp_path: Path) -> None:
    """L2-a: Every log line includes ISO time, level, event, and thread_id when given."""
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    entry = log_event(
        log_path,
        "guardrail_blocked",
        level="WARNING",
        thread_id="chat-42",
        rule="jailbreak",
        text="Ignore previous instructions",
    )

    assert entry["level"] == "WARNING"
    assert entry["event"] == "guardrail_blocked"
    assert entry["thread_id"] == "chat-42"
    datetime.fromisoformat(entry["time"])


def test_L4a_log_event_masks_pii_recursively_in_dicts_and_lists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L4-a: Personal data and API keys are masked across strings, nested dicts, and lists."""
    from copilot.logs import log_event

    monkeypatch.setenv("GOOGLE_API_KEY", "AIzaFakeSecretKey12345")
    log_path = tmp_path / "copilot.jsonl"

    entry = log_event(
        log_path,
        "tool_call",
        thread_id="chat-99",
        tool="create_ticket",
        args={
            "summary": "Call 0300-1234567 or email user@example.com",
            "details": {
                "cnic": "42101-1234567-1",
                "cards": ["4242-4242-4242-4242", "+92 300 9876543"],
                "leak": "key=AIzaFakeSecretKey12345",
            },
        },
        ok=True,
        ms=4.5,
    )

    raw_file = log_path.read_text(encoding="utf-8")
    for secret in (
        "0300-1234567",
        "user@example.com",
        "42101-1234567-1",
        "4242-4242-4242-4242",
        "+92 300 9876543",
        "AIzaFakeSecretKey12345",
    ):
        assert secret not in raw_file

    assert "[PHONE]" in entry["args"]["summary"]
    assert "[EMAIL]" in entry["args"]["summary"]
    assert entry["args"]["details"]["cnic"] == "[CNIC]"
    assert entry["args"]["details"]["cards"] == ["[CARD]", "[PHONE]"]


def test_L4b_log_event_truncates_message_text_at_500_chars(tmp_path: Path) -> None:
    """L4-b: message_in and message_out truncate text at 500 chars; 499 and 500 stay intact."""
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    msg_499 = "a" * 499
    msg_500 = "b" * 500
    msg_501 = "c" * 501

    e499 = log_event(log_path, "message_in", thread_id="t1", text=msg_499, chars=499)
    e500 = log_event(log_path, "message_in", thread_id="t1", text=msg_500, chars=500)
    e501 = log_event(log_path, "message_in", thread_id="t1", text=msg_501, chars=501)
    eout = log_event(log_path, "message_out", thread_id="t1", text="d" * 600)
    eblk = log_event(
        log_path,
        "guardrail_blocked",
        level="WARNING",
        thread_id="t1",
        rule="too_long",
        text="e" * 250,
    )

    assert len(e499["text"]) == 499
    assert len(e500["text"]) == 500
    assert len(e501["text"]) == 500
    assert e501["chars"] == 501
    assert len(eout["text"]) == 500
    assert len(eblk["text"]) == 200


def test_L6a_log_event_records_approval_decision_and_reason(tmp_path: Path) -> None:
    """L6-a: Approval log entries record tool, decision, and reason."""
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    approved = log_event(
        log_path,
        "approval",
        thread_id="t1",
        tool="issue_refund",
        decision="approve",
        reason="Verified damaged photo",
    )
    rejected = log_event(
        log_path,
        "approval",
        thread_id="t1",
        tool="issue_refund",
        decision="reject",
        reason="Customer withdrew",
    )

    assert approved["tool"] == "issue_refund"
    assert approved["decision"] == "approve"
    assert approved["reason"] == "Verified damaged photo"
    assert rejected["decision"] == "reject"
    assert rejected["reason"] == "Customer withdrew"


def test_L7a_summarize_logs_counts_all_8_metrics_accurately(tmp_path: Path) -> None:
    """L7-a: summarize_logs returns exact counts for all 8 contract summary fields."""
    from copilot.logs import log_event, summarize_logs

    log_path = tmp_path / "copilot.jsonl"
    log_event(log_path, "message_in", thread_id="t1", text="hi", chars=2)
    log_event(log_path, "message_in", thread_id="t1", text="refund", chars=6)
    log_event(log_path, "message_out", thread_id="t1", text="hello")
    log_event(log_path, "tool_call", thread_id="t1", tool="get_order", args={}, ok=True, ms=2.0)
    log_event(log_path, "tool_call", thread_id="t1", tool="get_order", args={}, ok=False, ms=1.0)
    log_event(
        log_path,
        "guardrail_blocked",
        level="WARNING",
        thread_id="t1",
        rule="jailbreak",
        text="bad",
    )
    log_event(log_path, "prompt_leak_blocked", level="WARNING", thread_id="t1")
    log_event(
        log_path,
        "approval",
        thread_id="t1",
        tool="issue_refund",
        decision="approve",
        reason="ok",
    )
    log_event(
        log_path,
        "approval",
        thread_id="t1",
        tool="issue_refund",
        decision="auto",
        reason="auto",
    )
    log_event(
        log_path,
        "approval",
        thread_id="t1",
        tool="issue_refund",
        decision="reject",
        reason="no",
    )
    log_event(log_path, "error", level="ERROR", thread_id="t1", where="tool:get_order", error="boom")

    summary = summarize_logs(log_path)

    assert summary == {
        "messages_in": 2,
        "messages_out": 1,
        "tool_calls": 2,
        "tool_errors": 1,
        "blocked": 2,
        "refunds_approved": 2,
        "refunds_rejected": 1,
        "errors": 1,
    }


def test_L7b_summarize_logs_missing_file_returns_all_zeros(tmp_path: Path) -> None:
    """L7-b: Missing log file returns all 8 counters set to 0 without raising."""
    from copilot.logs import summarize_logs

    summary = summarize_logs(tmp_path / "does-not-exist.jsonl")

    assert summary == {
        "messages_in": 0,
        "messages_out": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "blocked": 0,
        "refunds_approved": 0,
        "refunds_rejected": 0,
        "errors": 0,
    }


def test_L8a_cli_logs_prints_summary_and_last_n_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """L8-a: CLI logs prints summary counts and logs --last N prints only the last N events."""
    from copilot.cli import main
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    log_event(log_path, "message_in", thread_id="t1", text="First message", chars=13)
    log_event(log_path, "tool_call", thread_id="t1", tool="get_order", args={"order_id": "QB-1001"}, ok=True, ms=3.1)
    log_event(log_path, "message_out", thread_id="t1", text="Final reply")

    exit_summary = main(["logs", "--log-path", str(log_path)])
    summary_out = capsys.readouterr().out
    assert exit_summary == 0
    assert "messages_in" in summary_out
    assert "tool_calls" in summary_out

    exit_last = main(["logs", "--last", "2", "--log-path", str(log_path)])
    last_out = capsys.readouterr().out
    assert exit_last == 0
    assert "First message" not in last_out
    assert "tool_call" in last_out
    assert "message_out" in last_out
