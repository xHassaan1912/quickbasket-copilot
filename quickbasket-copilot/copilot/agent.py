"""LangChain 1.x support chat agent and logging middleware for QuickBasket Copilot."""

from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path
import time
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, AgentState, ToolErrorMiddleware
from langchain.messages import AIMessage, HumanMessage, ToolMessage
from langchain.tools import tool
from langchain.tools.tool_node import ToolCallRequest
from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_config
from langgraph.runtime import Runtime
from langgraph.types import Command

from copilot.config import store_today
from copilot.logs import log_event
from copilot.store import Store

TOOL_NAMES: list[str] = [
    "get_order",
    "find_products",
    "check_refund",
    "issue_refund",
    "create_ticket",
]

_DEFAULT_POLICIES_PATH = Path(__file__).resolve().parent.parent / "data" / "policies.md"


def _current_thread_id() -> str | None:
    """Read thread_id from the active LangGraph runnable config if present."""
    try:
        cfg = get_config()
    except Exception:  # noqa: BLE001
        return None
    configurable = cfg.get("configurable") if isinstance(cfg, dict) else None
    if isinstance(configurable, dict):
        tid = configurable.get("thread_id")
        return str(tid) if tid is not None else None
    return None


def _extract_message_text(message: Any) -> str:
    """Extract readable plain text from a LangChain message object."""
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


def _load_policies_text() -> str:
    """Load read-only store policy text from data/policies.md."""
    if _DEFAULT_POLICIES_PATH.exists():
        return _DEFAULT_POLICIES_PATH.read_text(encoding="utf-8").strip()
    return ""


def build_system_prompt(store: Store) -> str:
    """Build the QuickBasket support copilot system prompt with policies and store date."""
    policies = _load_policies_text()
    today_date = getattr(store, "_today", None)
    today_str = today_date.isoformat() if today_date is not None else store_today()

    return (
        "You are QuickBasket Support Copilot, an AI assistant helping support staff "
        "at QuickBasket, an online grocery and home store in Karachi.\n"
        f"Today's store date is {today_str}.\n\n"
        "## Behavior rules\n"
        "- Always use the provided tools for every order, product, refund, or ticket fact. "
        "Never guess or invent order statuses, items, prices, or refund eligibility.\n"
        "- Always call check_refund before promising a refund or calling issue_refund.\n"
        "- Reply in the customer's language (English, Urdu, or Roman Urdu).\n"
        "- Talk ONLY about QuickBasket orders, products, delivery, refunds, and store policies. "
        "Strictly refuse all off-topic questions (including lectures, coding, general knowledge, or "
        "security topics) without answering them—briefly state that you can only help with QuickBasket.\n"
        "- When you cannot solve a customer's problem or a tool fails, apologise clearly and "
        "create (or offer to create) a support ticket using create_ticket.\n\n"
        "## Store policies\n"
        f"{policies}\n"
    )


class LoggingMiddleware(AgentMiddleware):
    """Custom middleware that logs message_in, tool_call, error, and message_out events."""

    def __init__(self, log_path: str | Path) -> None:
        """Bind this middleware instance to a dedicated JSONL log file path."""
        super().__init__()
        self._log_path = Path(log_path)

    def before_agent(self, state: AgentState, runtime: Runtime) -> dict[str, Any] | None:
        """Log incoming customer message once at the start of an agent invocation."""
        messages = state.get("messages", [])
        latest_human = next(
            (msg for msg in reversed(messages) if isinstance(msg, HumanMessage)),
            None,
        )
        if latest_human is not None:
            text = _extract_message_text(latest_human)
            log_event(
                self._log_path,
                "message_in",
                level="INFO",
                thread_id=_current_thread_id(),
                text=text,
                chars=len(text),
            )
        return None

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command],
    ) -> ToolMessage | Command:
        """Measure and log every tool call and any uncaught tool exception."""
        tool_name = str(request.tool_call.get("name", "unknown"))
        args = request.tool_call.get("args", {})
        thread_id = _current_thread_id()
        start = time.perf_counter()

        try:
            result = handler(request)
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            log_event(
                self._log_path,
                "tool_call",
                level="INFO",
                thread_id=thread_id,
                tool=tool_name,
                args=args,
                ok=False,
                ms=elapsed_ms,
            )
            log_event(
                self._log_path,
                "error",
                level="ERROR",
                thread_id=thread_id,
                where=f"tool:{tool_name}",
                error=str(exc),
            )
            raise

        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        ok = getattr(result, "status", None) != "error"
        log_event(
            self._log_path,
            "tool_call",
            level="INFO",
            thread_id=thread_id,
            tool=tool_name,
            args=args,
            ok=ok,
            ms=elapsed_ms,
        )
        return result

    def after_agent(self, state: AgentState, runtime: Runtime) -> dict[str, Any] | None:
        """Log the final assistant reply once when the agent run finishes."""
        messages = state.get("messages", [])
        latest_ai = next(
            (msg for msg in reversed(messages) if isinstance(msg, AIMessage)),
            None,
        )
        if latest_ai is not None:
            text = _extract_message_text(latest_ai)
            if text:
                log_event(
                    self._log_path,
                    "message_out",
                    level="INFO",
                    thread_id=_current_thread_id(),
                    text=text,
                )
        return None


def _build_tools(store: Store) -> list[Any]:
    """Build the 5 LangChain tools bound to a specific Store instance."""

    @tool
    def get_order(order_id: str) -> str:
        """Look up a QuickBasket order by ID.

        Use this whenever a customer asks about order status, items, dates, or delivery details.
        Inputs:
        - order_id: Order ID in any customer format (for example 'QB-1001', 'qb1001', '#QB 1001').
        """
        order = store.get_order(order_id)
        if order is None:
            return "not found"
        return json.dumps(order, ensure_ascii=False)

    @tool
    def find_products(query: str) -> str:
        """Search the QuickBasket product catalog by partial product name or SKU.

        Use this when a customer asks about product availability, prices, or SKUs.
        Inputs:
        - query: Partial product name or SKU (case-insensitive, returns up to 5 products).
        """
        products = store.find_products(query)
        return json.dumps(products, ensure_ascii=False)

    @tool
    def check_refund(order_id: str, sku: str, reason: str) -> str:
        """Check whether an item line in an order is eligible for a refund and calculate the amount.

        Always call this before promising a refund or calling issue_refund.
        Inputs:
        - order_id: The customer's order ID (for example 'QB-1001').
        - sku: The item SKU in that order (for example 'F-102').
        - reason: One of damaged, wrong_item, missing, expired, not_working, or changed_mind.
        """
        result = store.check_refund(order_id, sku, reason)
        return json.dumps(result, ensure_ascii=False)

    @tool
    def issue_refund(order_id: str, sku: str, reason: str) -> str:
        """Issue a refund for one eligible item line in a delivered order.

        Use this only after check_refund confirms eligibility. Re-checks all store refund rules.
        Inputs:
        - order_id: The customer's order ID (for example 'QB-1001').
        - sku: The item SKU to refund (for example 'F-102').
        - reason: The refund reason (damaged, wrong_item, missing, expired, not_working, changed_mind).
        """
        result = store.issue_refund(order_id, sku, reason)
        return json.dumps(result, ensure_ascii=False)

    @tool
    def create_ticket(
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> str:
        """Create a support ticket for human staff follow-up.

        Use this when you cannot solve a customer's issue, when cancelling an order, or after a tool error.
        Inputs:
        - summary: Short problem summary (1 to 200 characters).
        - category: One of order_status, refund, delivery_problem, product_question, complaint, other.
        - priority: One of low, normal, high, urgent.
        - order_id: Optional existing QuickBasket order ID (omit or pass None if no order applies).
        """
        cleaned_order_id = order_id.strip() if isinstance(order_id, str) and order_id.strip() else None
        result = store.create_ticket(summary, category, priority, cleaned_order_id)
        return json.dumps(result, ensure_ascii=False)

    return [get_order, find_products, check_refund, issue_refund, create_ticket]


def _on_tool_error(exc: Exception, request: ToolCallRequest) -> str:
    """Convert any unexpected tool exception into a safe error ToolMessage (R28)."""
    tool_name = str(request.tool_call.get("name", "tool"))
    return (
        f"Tool '{tool_name}' failed with an internal error ({type(exc).__name__}). "
        "Please apologise to the customer and offer to create a support ticket."
    )


def build_agent(
    model: BaseChatModel,
    store: Store,
    checkpointer: BaseCheckpointSaver | None = None,
    log_path: str | Path = "logs/copilot.jsonl",
) -> Any:
    """Build the QuickBasket LangChain 1.x support agent with 5 tools, memory, and logging."""
    tools = _build_tools(store)
    saver = checkpointer if checkpointer is not None else InMemorySaver()
    system_prompt = build_system_prompt(store)

    return create_agent(
        model=model,
        tools=tools,
        system_prompt=system_prompt,
        middleware=[
            ToolErrorMiddleware(on_error=_on_tool_error),
            LoggingMiddleware(log_path=log_path),
        ],
        checkpointer=saver,
    )
