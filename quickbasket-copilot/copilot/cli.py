"""Terminal CLI for QuickBasket Support Copilot (chat and logs commands)."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
import sys
from typing import Any
from uuid import uuid4

from langchain.messages import AIMessage, HumanMessage

from copilot.agent import build_agent
from copilot.config import get_model
from copilot.logs import read_last_logs, summarize_logs
from copilot.store import Store

DEFAULT_LOG_PATH = Path("logs/copilot.jsonl")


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


def run_chat_turn(
    agent: Any,
    thread_id: str,
    user_text: str,
    on_tool: Callable[[str], None] | None = None,
) -> str:
    """Run one chat turn, streaming tool steps and returning the final reply after completion."""
    config = {"configurable": {"thread_id": thread_id}}
    final_reply = ""

    for update in agent.stream(
        {"messages": [HumanMessage(content=user_text)]},
        config=config,
        stream_mode="updates",
    ):
        if not isinstance(update, dict):
            continue
        for node_output in update.values():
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
                    if text:
                        final_reply = text

    if not final_reply and hasattr(agent, "get_state"):
        state = agent.get_state(config)
        values = getattr(state, "values", None)
        if isinstance(values, dict):
            for msg in reversed(values.get("messages", [])):
                if isinstance(msg, AIMessage):
                    text = _extract_reply_text(msg).strip()
                    if text:
                        final_reply = text
                        break

    return final_reply


def run_chat_loop(
    agent: Any,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> int:
    """Run the interactive staff chat loop with new-chat and exit commands (R26, R27)."""
    thread_id = uuid4().hex[:12]
    output_fn("QuickBasket Support Copilot (type 'new' for a new chat, 'exit' to quit)")

    while True:
        try:
            raw = input_fn("You: ")
        except (EOFError, KeyboardInterrupt):
            output_fn("\nGoodbye!")
            return 0

        command = raw.strip().lower()
        if command == "exit":
            output_fn("Goodbye!")
            return 0
        if command == "new":
            thread_id = uuid4().hex[:12]
            output_fn("Started a new chat.")
            continue

        try:
            reply = run_chat_turn(
                agent=agent,
                thread_id=thread_id,
                user_text=raw,
                on_tool=lambda name: output_fn(f"... using {name}"),
            )
        except Exception as exc:  # noqa: BLE001
            output_fn(f"Copilot: Sorry, something went wrong ({type(exc).__name__}). Please try again.")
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


def _cmd_chat(log_path: Path) -> int:
    """Handle `copilot.cli chat` using the configured model from .env."""
    try:
        model = get_model()
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    store = Store()
    agent = build_agent(model=model, store=store, log_path=log_path)
    return run_chat_loop(agent=agent)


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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for QuickBasket Support Copilot."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "chat":
        return _cmd_chat(log_path=args.log_path)
    if args.command == "logs":
        return _cmd_logs(log_path=args.log_path, last=args.last)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
