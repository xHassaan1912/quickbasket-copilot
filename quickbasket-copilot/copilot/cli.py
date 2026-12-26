"""Terminal CLI for QuickBasket Support Copilot (chat, approval, and logs commands)."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
import sys
from typing import Any
from uuid import uuid4

from langchain.messages import AIMessage, HumanMessage
from langgraph.types import Command

from copilot.agent import build_agent
from copilot.config import (
    db_path as configured_db_path,
    get_embeddings,
    get_model,
    get_vector_client,
    pinecone_settings,
)
from copilot.knowledge import build_index
from copilot.logs import log_event, read_last_logs, summarize_logs
from copilot.store import Store
from copilot.tickets import (
    TicketDesk,
    approve_refund_ticket,
    reject_refund_ticket,
)
from copilot.triage import TicketTriage, triage_message

DEFAULT_LOG_PATH = Path("logs/copilot.jsonl")

ApprovalHandler = Callable[[dict[str, Any]], tuple[str, str]]


def _extract_reply_text(message: Any) -> str:
    """Extract plain text from a LangChain AI message."""
    text_attr = getattr(message, "text", None)
    if isinstance(text_attr, str) and text_attr:
        return text_attr
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "".join(parts)
    return str(content)


def _extract_action_requests(interrupts: list[Any]) -> list[dict[str, Any]]:
    """Extract human-in-the-loop action_request dicts from LangGraph interrupt payloads."""
    requests: list[dict[str, Any]] = []
    for item in interrupts:
        value = getattr(item, "value", item)
        if isinstance(value, dict) and isinstance(value.get("action_requests"), list):
            for req in value["action_requests"]:
                if isinstance(req, dict):
                    requests.append(req)
    return requests


def _prompt_staff_approval(
    action_request: dict[str, Any],
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> tuple[str, str]:
    """Display refund details to staff and return ('approve'|'reject', reason)."""
    tool_name = str(action_request.get("name", "issue_refund"))
    args = action_request.get("args", {})
    output_fn("\n--- Staff Approval Required ---")
    output_fn(f"Tool: {tool_name}")
    if isinstance(args, dict):
        details = ", ".join(f"{k}={v}" for k, v in args.items())
        output_fn(f"Details: {details}")
    else:
        output_fn(f"Details: {args}")

    decision = ""
    while decision not in {"approve", "reject"}:
        try:
            raw_choice = input_fn("Approve or reject? (approve/reject): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "reject", "Staff cancelled prompt"
        if raw_choice in {"approve", "a", "yes", "y"}:
            decision = "approve"
        elif raw_choice in {"reject", "r", "no", "n"}:
            decision = "reject"
        else:
            output_fn("Please type 'approve' or 'reject'.")

    try:
        reason = input_fn("Reason (optional): ").strip()
    except (EOFError, KeyboardInterrupt):
        reason = ""

    return decision, reason


def run_chat_turn(
    agent: Any,
    thread_id: str,
    user_text: str,
    on_tool: Callable[[str], None] | None = None,
    on_approval: ApprovalHandler | None = None,
    log_path: str | Path | None = None,
) -> str:
    """Run one chat turn, handling tool updates and HITL refund approvals, then return final reply."""
    config = {"configurable": {"thread_id": thread_id}}
    payload: Any = {"messages": [HumanMessage(content=user_text)]}
    final_reply = ""

    while True:
        interrupts: list[Any] = []
        for update in agent.stream(
            payload,
            config=config,
            stream_mode="updates",
        ):
            if not isinstance(update, dict):
                continue
            for node_name, node_output in update.items():
                if node_name == "__interrupt__":
                    if isinstance(node_output, (list, tuple)):
                        interrupts.extend(node_output)
                    else:
                        interrupts.append(node_output)
                    continue
                if not isinstance(node_output, dict):
                    continue
                messages = node_output.get("messages")
                if not isinstance(messages, list):
                    continue
                for msg in messages:
                    if isinstance(msg, AIMessage):
                        if msg.tool_calls and on_tool is not None:
                            for tool_call in msg.tool_calls:
                                tool_name = str(tool_call.get("name", "tool"))
                                on_tool(tool_name)
                        text = _extract_reply_text(msg).strip()
                        if text and not msg.tool_calls:
                            final_reply = text

        if not interrupts:
            break

        action_requests = _extract_action_requests(interrupts)
        decisions: list[dict[str, Any]] = []
        for req in action_requests:
            tool_name = str(req.get("name", "issue_refund"))
            if on_approval is not None:
                decision, reason = on_approval(req)
            else:
                decision, reason = "reject", "No approval handler configured"

            if log_path is not None:
                log_event(
                    log_path,
                    "approval",
                    level="INFO",
                    thread_id=thread_id,
                    tool=tool_name,
                    decision=decision,
                    reason=reason,
                )

            if decision == "approve":
                decisions.append({"type": "approve"})
            else:
                decisions.append(
                    {
                        "type": "reject",
                        "message": reason or "Refund request was rejected by staff.",
                    }
                )

        payload = Command(resume={"decisions": decisions})

    # Read final post-middleware AIMessage from state so PII/canary redactions are authoritative
    if hasattr(agent, "get_state"):
        state = agent.get_state(config)
        values = getattr(state, "values", None)
        if isinstance(values, dict):
            for msg in reversed(values.get("messages", [])):
                if isinstance(msg, AIMessage) and not msg.tool_calls:
                    text = _extract_reply_text(msg).strip()
                    if text:
                        return text

    return final_reply


def run_chat_loop(
    agent: Any,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    log_path: str | Path | None = None,
    model: Any | None = None,
) -> int:
    """Run the interactive staff chat loop with /triage, new-chat, exit, and HITL approval."""
    thread_id = uuid4().hex[:12]
    last_user_message = ""
    output_fn(
        "QuickBasket Support Copilot "
        "(type '/triage <msg>' or '/triage' for last msg, 'new' for a new chat, 'exit' to quit)"
    )

    def _approval_callback(action_request: dict[str, Any]) -> tuple[str, str]:
        return _prompt_staff_approval(action_request, input_fn=input_fn, output_fn=output_fn)

    while True:
        try:
            raw = input_fn("You: ")
        except (EOFError, KeyboardInterrupt):
            output_fn("\nGoodbye!")
            return 0

        stripped = raw.strip()
        command = stripped.lower()
        if command == "exit":
            output_fn("Goodbye!")
            return 0
        if command == "new":
            thread_id = uuid4().hex[:12]
            last_user_message = ""
            output_fn("Started a new chat.")
            continue
        if command == "/triage" or command.startswith("/triage "):
            target_text = stripped[len("/triage") :].strip() or last_user_message
            if not target_text:
                output_fn("Usage: /triage <customer message>")
                continue
            try:
                triage_model = model if model is not None else get_model()
                triage_result = triage_message(target_text, triage_model)
                output_fn(format_triage(triage_result))
            except Exception as exc:  # noqa: BLE001
                output_fn(f"Triage failed ({type(exc).__name__}): {exc}")
            continue

        if stripped:
            last_user_message = raw

        try:
            reply = run_chat_turn(
                agent=agent,
                thread_id=thread_id,
                user_text=raw,
                on_tool=lambda name: output_fn(f"... using {name}"),
                on_approval=_approval_callback,
                log_path=log_path,
            )
        except Exception as exc:  # noqa: BLE001
            output_fn(
                f"Copilot: Sorry, something went wrong ({type(exc).__name__}). Please try again."
            )
            continue

        output_fn(f"Copilot: {reply}")


def format_log_summary(summary: dict[str, int]) -> str:
    """Format the 8 log summary metrics into a readable terminal block (L7, L8)."""
    lines = ["Log Summary:"]
    for key, value in summary.items():
        lines.append(f"  {key:<18} {value}")
    return "\n".join(lines)


def format_log_entry(entry: dict[str, Any]) -> str:
    """Format a single JSONL log entry as one readable line for --last N (L8)."""
    timestamp = str(entry.get("time", ""))
    level = str(entry.get("level", "INFO"))
    event = str(entry.get("event", ""))
    thread_id = str(entry.get("thread_id", "-"))

    extras = [
        f"{k}={v}"
        for k, v in entry.items()
        if k not in {"time", "level", "event", "thread_id"}
    ]
    detail = " ".join(extras)
    if detail:
        return f"{timestamp} | {level:<7} | {event:<19} | {thread_id} | {detail}"
    return f"{timestamp} | {level:<7} | {event:<19} | {thread_id}"


def _cmd_logs(log_path: Path, last: int | None) -> int:
    """Handle `copilot.cli logs` and `copilot.cli logs --last N`."""
    if last is not None:
        entries = read_last_logs(log_path, last=last)
        if not entries:
            print("No log entries found.")
            return 0
        for entry in entries:
            print(format_log_entry(entry))
        return 0

    summary = summarize_logs(log_path)
    print(format_log_summary(summary))
    return 0


def format_triage(triage: TicketTriage) -> str:
    """Format a TicketTriage result cleanly for terminal display (R19)."""
    lines = [
        "Ticket Triage:",
        f"  {'category':<12} {triage.category}",
        f"  {'priority':<12} {triage.priority}",
        f"  {'language':<12} {triage.language}",
        f"  {'order_id':<12} {triage.order_id}",
        f"  {'needs_human':<12} {triage.needs_human}",
        f"  {'summary':<12} {triage.summary}",
    ]
    return "\n".join(lines)


def _cmd_triage(message: str) -> int:
    """Handle `copilot.cli triage "message"` using the configured model."""
    try:
        model = get_model()
        result = triage_message(message, model)
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"Triage failed: {exc}", file=sys.stderr)
        return 1

    print(format_triage(result))
    return 0


def _cmd_chat(log_path: Path) -> int:
    """Handle `copilot.cli chat` using the configured model from .env."""
    try:
        model = get_model()
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    store = Store()
    agent = build_agent(model=model, store=store, log_path=log_path)
    return run_chat_loop(agent=agent, log_path=log_path, model=model)


def _cmd_rebuild_index(folder: Path, collection: str | None) -> int:
    """Handle `copilot.cli rebuild-index` to recreate the Pinecone help center index (K5)."""
    try:
        settings = pinecone_settings()
        index_name = collection or str(settings["index_name"])
        client = get_vector_client()
        embeddings = get_embeddings()
        summary = build_index(
            client=client,
            embeddings=embeddings,
            collection=index_name,
            folder=folder,
            cloud=str(settings["cloud"]),
            region=str(settings["region"]),
        )
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"Rebuild index failed: {exc}", file=sys.stderr)
        return 1

    print(
        f"Rebuilt help index '{index_name}': "
        f"{summary['pages']} pages, {summary['chunks']} chunks."
    )
    return 0


def _format_ticket_details(ticket: dict[str, Any]) -> str:
    """Format a full T2 ticket record for staff terminal display (T11)."""
    lines = [
        f"Ticket {ticket['ticket_id']} ({ticket['status']} | {ticket['priority']})",
        f"  customer_id  : {ticket['customer_id']}",
        f"  order_id     : {ticket['order_id'] or '-'}",
        f"  category     : {ticket['category']}",
        f"  reason       : {ticket['reason']}",
        f"  summary      : {ticket['summary']}",
        f"  created_at   : {ticket['created_at']}",
        f"  updated_at   : {ticket['updated_at']}",
        f"  chat_summary : {ticket['chat_summary'] or '-'}",
        f"  staff_reply  : {ticket['staff_reply'] or '-'}",
        f"  internal_note: {ticket['internal_note'] or '-'}",
    ]
    if ticket.get("sku") or ticket.get("amount") is not None:
        lines.append(
            f"  refund       : sku={ticket.get('sku')} amount=Rs {ticket.get('amount')} "
            f"reason={ticket.get('refund_reason')}"
        )
    return "\n".join(lines)


def _cmd_staff(args: argparse.Namespace) -> int:
    """Handle `copilot.cli staff` terminal desk subcommands (T11, T12)."""
    active_db = str(args.db_path) if args.db_path is not None else configured_db_path()
    log_path = Path(args.log_path)
    desk = TicketDesk(db_path=active_db)
    action = str(args.staff_action)

    if action == "tickets":
        tickets = desk.open_tickets()
        if not tickets:
            print("No open tickets.")
            return 0
        for t in tickets:
            order_part = t["order_id"] or "-"
            print(
                f"{t['ticket_id']} | {t['priority']:<6} | {t['status']:<19} | "
                f"{t['customer_id']} | {order_part:<7} | {t['reason']:<15} | {t['summary']}"
            )
        return 0

    if action == "ticket":
        ticket = desk.get(args.ticket_id)
        if ticket is None:
            print(f"Ticket '{args.ticket_id}' not found.", file=sys.stderr)
            return 1
        print(_format_ticket_details(ticket))
        return 0

    if action == "reply":
        before = desk.get(args.ticket_id)
        res = desk.reply(args.ticket_id, args.text)
        if not res.get("ok"):
            print(f"Error: {res.get('error')}", file=sys.stderr)
            return 1
        log_event(
            log_path,
            "ticket_updated",
            level="INFO",
            customer_id=before["customer_id"] if before else None,
            ticket_id=args.ticket_id.strip().upper(),
            status="waiting_on_customer",
        )
        print(f"Replied to {args.ticket_id.strip().upper()} (status: waiting_on_customer).")
        return 0

    if action == "status":
        before = desk.get(args.ticket_id)
        res = desk.set_status(args.ticket_id, args.status)
        if not res.get("ok"):
            print(f"Error: {res.get('error')}", file=sys.stderr)
            return 1
        new_status = args.status.strip().lower()
        log_event(
            log_path,
            "ticket_updated",
            level="INFO",
            customer_id=before["customer_id"] if before else None,
            ticket_id=args.ticket_id.strip().upper(),
            status=new_status,
        )
        print(f"Updated {args.ticket_id.strip().upper()} to status '{new_status}'.")
        return 0

    if action == "approve":
        before = desk.get(args.ticket_id)
        store = Store(db_path=active_db)
        res = approve_refund_ticket(desk, store, args.ticket_id)
        if not res.get("ok"):
            print(f"Refund approval refused: {res.get('error')}", file=sys.stderr)
            return 1
        cid = before["customer_id"] if before else None
        tid = args.ticket_id.strip().upper()
        log_event(
            log_path,
            "refund_paid",
            level="INFO",
            customer_id=cid,
            refund_id=res["refund_id"],
            amount=res["amount"],
        )
        log_event(
            log_path,
            "ticket_updated",
            level="INFO",
            customer_id=cid,
            ticket_id=tid,
            status="resolved",
        )
        print(
            f"Approved refund ticket {tid}: paid Rs {res['amount']} "
            f"(Refund ID: {res['refund_id']})."
        )
        return 0

    if action == "reject":
        before = desk.get(args.ticket_id)
        res = reject_refund_ticket(desk, args.ticket_id, args.reason)
        if not res.get("ok"):
            print(f"Error: {res.get('error')}", file=sys.stderr)
            return 1
        tid = args.ticket_id.strip().upper()
        log_event(
            log_path,
            "ticket_updated",
            level="INFO",
            customer_id=before["customer_id"] if before else None,
            ticket_id=tid,
            status="resolved",
        )
        print(f"Rejected refund ticket {tid} (status: resolved).")
        return 0

    return 1


def _build_parser() -> argparse.ArgumentParser:
    """Create the argument parser for copilot.cli."""
    parser = argparse.ArgumentParser(prog="python -m copilot.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)

    chat_parser = subparsers.add_parser("chat", help="Start interactive staff support chat")
    chat_parser.add_argument(
        "--log-path",
        type=Path,
        default=DEFAULT_LOG_PATH,
        help="Path to the JSONL log file (default: logs/copilot.jsonl)",
    )

    logs_parser = subparsers.add_parser("logs", help="View log summary or recent entries")
    logs_parser.add_argument(
        "--last",
        type=int,
        default=None,
        help="Show the last N log lines in readable form",
    )
    logs_parser.add_argument(
        "--log-path",
        type=Path,
        default=DEFAULT_LOG_PATH,
        help="Path to the JSONL log file (default: logs/copilot.jsonl)",
    )

    triage_parser = subparsers.add_parser("triage", help="Classify one customer message")
    triage_parser.add_argument("message", help="Customer message text to triage")

    rebuild_parser = subparsers.add_parser(
        "rebuild-index",
        help="Rebuild the Pinecone help center knowledge base index",
    )
    rebuild_parser.add_argument(
        "--folder",
        type=Path,
        default=Path("data/help"),
        help="Folder containing help center Markdown pages (default: data/help)",
    )
    rebuild_parser.add_argument(
        "--collection",
        default=None,
        help="Pinecone index name override (defaults to PINECONE_INDEX)",
    )

    staff_parser = subparsers.add_parser("staff", help="Staff terminal ticket desk (T11)")
    staff_parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Optional SQLite DB path override (defaults to DB_PATH)",
    )
    staff_parser.add_argument(
        "--log-path",
        type=Path,
        default=DEFAULT_LOG_PATH,
        help="Path to the JSONL log file (default: logs/copilot.jsonl)",
    )
    staff_sub = staff_parser.add_subparsers(dest="staff_action", required=True)
    staff_sub.add_parser("tickets", help="List open tickets (urgent first, oldest first)")

    staff_one = staff_sub.add_parser("ticket", help="Show full details for one ticket")
    staff_one.add_argument("ticket_id", help="Ticket ID (for example T-0001)")

    staff_reply = staff_sub.add_parser("reply", help="Reply to a ticket (sets waiting_on_customer)")
    staff_reply.add_argument("ticket_id", help="Ticket ID (for example T-0001)")
    staff_reply.add_argument("text", help="Reply message to customer")

    staff_status = staff_sub.add_parser("status", help="Change ticket status (T3)")
    staff_status.add_argument("ticket_id", help="Ticket ID (for example T-0001)")
    staff_status.add_argument("status", help="New status")

    staff_approve = staff_sub.add_parser("approve", help="Approve a refund ticket")
    staff_approve.add_argument("ticket_id", help="Refund ticket ID (for example T-0001)")

    staff_reject = staff_sub.add_parser("reject", help="Reject a refund ticket with reason")
    staff_reject.add_argument("ticket_id", help="Refund ticket ID (for example T-0001)")
    staff_reject.add_argument("reason", help="Reason for rejecting the refund")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for QuickBasket Support Copilot."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "chat":
        return _cmd_chat(log_path=args.log_path)
    if args.command == "logs":
        return _cmd_logs(log_path=args.log_path, last=args.last)
    if args.command == "triage":
        return _cmd_triage(message=args.message)
    if args.command == "rebuild-index":
        return _cmd_rebuild_index(folder=args.folder, collection=args.collection)
    if args.command == "staff":
        return _cmd_staff(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
