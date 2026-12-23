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
from copilot.config import get_embeddings, get_model, get_vector_client, pinecone_settings
from copilot.knowledge import build_index
from copilot.logs import log_event, read_last_logs, summarize_logs
from copilot.store import Store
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
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
