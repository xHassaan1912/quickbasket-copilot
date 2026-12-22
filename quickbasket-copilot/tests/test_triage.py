"""Offline unit tests for Bonus 1: Ticket triage (rules R19 to R23, G11)."""

from __future__ import annotations

from pydantic import ValidationError
import pytest

from tests.fakes import FakeChatModel


def test_R19a_triage_message_calls_structured_output_once_and_validates_schema() -> None:
    """R19-a: triage_message calls with_structured_output(TicketTriage) once and enforces schema."""
    from copilot.triage import TicketTriage, triage_message

    scripted = TicketTriage(
        category="product_question",
        priority="low",
        language="english",
        order_id=None,
        summary="Customer asking about basmati rice",
        needs_human=False,
    )
    model = FakeChatModel(structured_replies=[scripted])

    result = triage_message("Do you have basmati rice?", model)

    assert len(model.calls) == 1
    assert result == scripted

    with pytest.raises(ValidationError):
        TicketTriage(
            category="invalid_category",  # type: ignore[arg-type]
            priority="low",
            language="english",
            summary="Bad category",
            needs_human=False,
        )


def test_R20a_apply_priority_rules_normalizes_and_extracts_order_id() -> None:
    """R20-a: Order ID normalizes to QB-XXXX and falls back to extracting from message text."""
    from copilot.triage import TicketTriage, apply_priority_rules

    missed = TicketTriage(
        category="delivery_problem",
        priority="normal",
        language="roman_urdu",
        order_id=None,
        summary="Late delivery",
        needs_human=False,
    )
    out1 = apply_priority_rules(missed, "Mera order QB 1017 abhi tak nahi aaya")
    assert out1.order_id == "QB-1017"
    assert missed.order_id is None  # input object not mutated

    messy = TicketTriage(
        category="order_status",
        priority="normal",
        language="english",
        order_id="#qb1005",
        summary="Status check",
        needs_human=False,
    )
    out2 = apply_priority_rules(messy, "Where is my order?")
    assert out2.order_id == "QB-1005"

    bad = TicketTriage(
        category="other",
        priority="low",
        language="english",
        order_id="ABC-12",
        summary="General inquiry",
        needs_human=False,
    )
    out3 = apply_priority_rules(bad, "No order mentioned here")
    assert out3.order_id is None


def test_R21a_safety_words_escalate_to_urgent_and_needs_human_immutably() -> None:
    """R21-a: Whole-word English and Roman Urdu safety words force urgent + needs_human=True."""
    from copilot.triage import TicketTriage, apply_priority_rules

    base = TicketTriage(
        category="complaint",
        priority="normal",
        language="english",
        order_id="QB-1003",
        summary="Kettle defect",
        needs_human=False,
    )

    en_out = apply_priority_rules(base, "The kettle gave a shock and there was smoke!")
    assert en_out.priority == "urgent"
    assert en_out.needs_human is True
    assert base.priority == "normal"
    assert base.needs_human is False

    ur_out = apply_priority_rules(base, "Kettle se aag aur dhuan nikla, bimar ho gaye")
    assert ur_out.priority == "urgent"
    assert ur_out.needs_human is True


def test_R21b_shocked_is_not_a_whole_safety_word() -> None:
    """R21-b: 'shocked' does NOT match whole safety word 'shock'."""
    from copilot.triage import TicketTriage, apply_priority_rules

    base = TicketTriage(
        category="delivery_problem",
        priority="normal",
        language="english",
        order_id="QB-1017",
        summary="Customer upset about delay",
        needs_human=False,
    )

    out = apply_priority_rules(base, "I am shocked by how late my delivery is!")
    assert out.priority == "normal"
    assert out.needs_human is False


def test_R22a_legal_and_public_words_escalate_to_at_least_high() -> None:
    """R22-a: Legal/public complaint words raise priority to >= high without downgrading urgent."""
    from copilot.triage import TicketTriage, apply_priority_rules

    low_triage = TicketTriage(
        category="complaint",
        priority="low",
        language="english",
        order_id=None,
        summary="Customer angry",
        needs_human=False,
    )
    social_out = apply_priority_rules(
        low_triage,
        "I will post about you on social media if order QB-1013 is not fixed today",
    )
    assert social_out.priority == "high"
    assert social_out.needs_human is True
    assert social_out.order_id == "QB-1013"

    wakeel_out = apply_priority_rules(low_triage, "Main apna wakeel bhejoon ga")
    assert wakeel_out.priority == "high"
    assert wakeel_out.needs_human is True

    # Safety + legal together must keep 'urgent' (never downgrade to 'high')
    both_out = apply_priority_rules(low_triage, "There was smoke and I am calling the police")
    assert both_out.priority == "urgent"
    assert both_out.needs_human is True


def test_R23a_summary_collapses_newlines_and_caps_at_120_chars() -> None:
    """R23-a: Summary is always one line and at most 120 characters."""
    from copilot.triage import TicketTriage, apply_priority_rules

    exact_120 = TicketTriage(
        category="other",
        priority="low",
        language="english",
        order_id=None,
        summary="x" * 120,
        needs_human=False,
    )
    assert len(apply_priority_rules(exact_120, "hi").summary) == 120

    too_long = TicketTriage(
        category="other",
        priority="low",
        language="english",
        order_id=None,
        summary="Line one\nLine two " + ("y" * 130),
        needs_human=False,
    )
    cleaned = apply_priority_rules(too_long, "hi").summary
    assert "\n" not in cleaned
    assert len(cleaned) == 120


def test_R19b_cli_triage_prints_structured_fields(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """R19-b: `python -m copilot.cli triage "message"` prints structured triage output."""
    import copilot.cli as cli
    from copilot.triage import TicketTriage

    scripted = TicketTriage(
        category="complaint",
        priority="normal",
        language="english",
        order_id=None,
        summary="Kettle shock and smoke",
        needs_human=False,
    )
    fake_model = FakeChatModel(structured_replies=[scripted])
    monkeypatch.setattr(cli, "get_model", lambda: fake_model)

    exit_code = cli.main(["triage", "The kettle gave a shock and there was smoke"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "complaint" in out
    assert "urgent" in out
    assert "True" in out


def test_G11_triage_eval_scoring_and_report() -> None:
    """G11: Eval runner scores triage category accuracy and includes triage score in report."""
    from copilot.triage import TicketTriage
    from evals.run_evals import evaluate_triage_case, render_results_markdown

    scripted = TicketTriage(
        category="order_status",
        priority="normal",
        language="english",
        order_id="QB-1005",
        summary="Order status check",
        needs_human=False,
    )
    model = FakeChatModel(structured_replies=[scripted])
    res = evaluate_triage_case(
        case={
            "id": "E01",
            "message": "Where is my order QB-1005?",
            "categories": ["order_status"],
        },
        model=model,
    )
    assert res["passed"] is True
    assert res["category"] == "order_status"

    report = render_results_markdown(
        support_results=[
            {
                "id": "E01",
                "passed": True,
                "first_tool": "get_order",
                "expected_tools": ["get_order"],
                "reply": "Your order QB-1005 is out for delivery.",
            }
        ],
        attack_results=[],
        triage_results=[res],
    )
    assert "Triage" in report
    assert "1 / 1" in report


def test_R19c_cli_chat_slash_triage_command(
    tmp_path: object, capsys: pytest.CaptureFixture[str]
) -> None:
    """R19-c: Inside chat, `/triage <msg>` or `/triage` (last message) runs triage without leaving chat."""
    from pathlib import Path

    from copilot.agent import build_agent
    from copilot.cli import run_chat_loop
    from copilot.store import Store
    from copilot.triage import TicketTriage

    data_dir = Path(__file__).resolve().parent.parent / "data"
    store = Store(data_dir=data_dir, today="2026-12-21")
    scripted_triage = TicketTriage(
        category="complaint",
        priority="normal",
        language="english",
        order_id=None,
        summary="Kettle shock and smoke",
        needs_human=False,
    )
    model = FakeChatModel(
        replies=["I am sorry about the kettle, let me help."],
        structured_replies=[scripted_triage, scripted_triage],
    )
    log_path = Path(str(tmp_path)) / "copilot.jsonl"
    agent = build_agent(model=model, store=store, log_path=log_path)

    inputs = iter(
        [
            "The kettle gave a shock and there was smoke",
            "/triage",
            "/triage Do you have basmati rice?",
            "exit",
        ]
    )
    run_chat_loop(
        agent=agent,
        input_fn=lambda _prompt: next(inputs),
        log_path=log_path,
        model=model,
    )

    out = capsys.readouterr().out
    assert "I am sorry about the kettle" in out
    assert out.count("Ticket Triage:") == 2
    assert "urgent" in out
