"""FastAPI backend for QuickBasket Support Copilot (Bonus 3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langchain.messages import AIMessage, HumanMessage
from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.types import Command
from pydantic import BaseModel, Field, field_validator

from copilot.agent import build_agent
from copilot.cli import _extract_action_requests, _extract_reply_text
from copilot.config import get_model
from copilot.logs import log_event, summarize_logs
from copilot.store import Store

DEFAULT_LOG_PATH = Path("logs/copilot.jsonl")
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


class ChatRequest(BaseModel):
    """Request body for POST /chat."""

    thread_id: str
    message: str

    @field_validator("thread_id")
    @classmethod
    def _validate_thread_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("thread_id must not be empty.")
        return cleaned


class ApprovalRequest(BaseModel):
    """Request body for POST /approve."""

    thread_id: str
    decision: Literal["approve", "reject"]
    reason: str = ""

    @field_validator("thread_id")
    @classmethod
    def _validate_thread_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("thread_id must not be empty.")
        return cleaned


class PendingApproval(BaseModel):
    """Details of a single tool call paused for staff approval."""

    name: str
    args: dict[str, Any] = Field(default_factory=dict)
    description: str = ""


class ChatResponse(BaseModel):
    """Response body for POST /chat and POST /approve."""

    status: Literal["ok", "approval_required"]
    thread_id: str
    reply: str = ""
    tools_called: list[str] = Field(default_factory=list)
    pending_approvals: list[PendingApproval] = Field(default_factory=list)


def create_app(
    model: BaseChatModel,
    store: Store | None = None,
    log_path: str | Path = DEFAULT_LOG_PATH,
) -> FastAPI:
    """Create an isolated FastAPI application backed by the given model, store, and log path."""
    active_store = store if store is not None else Store()
    resolved_log_path = Path(log_path)
    agent = build_agent(model=model, store=active_store, log_path=resolved_log_path)
    pending_by_thread: dict[str, list[dict[str, Any]]] = {}

    app = FastAPI(title="QuickBasket Support Copilot API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _run_step(thread_id: str, payload: Any) -> ChatResponse:
        config = {"configurable": {"thread_id": thread_id}}
        tools_called: list[str] = []
        interrupts: list[Any] = []
        fallback_reply = ""

        for update in agent.stream(payload, config=config, stream_mode="updates"):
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
                        if msg.tool_calls:
                            for tool_call in msg.tool_calls:
                                tools_called.append(str(tool_call.get("name", "tool")))
                        else:
                            text = _extract_reply_text(msg).strip()
                            if text:
                                fallback_reply = text

        if interrupts:
            action_requests = _extract_action_requests(interrupts)
            pending_by_thread[thread_id] = action_requests
            pending_models = [
                PendingApproval(
                    name=str(req.get("name", "issue_refund")),
                    args=dict(req.get("args", {})) if isinstance(req.get("args"), dict) else {},
                    description=str(req.get("description", "")),
                )
                for req in action_requests
            ]
            return ChatResponse(
                status="approval_required",
                thread_id=thread_id,
                reply="",
                tools_called=tools_called,
                pending_approvals=pending_models,
            )

        pending_by_thread.pop(thread_id, None)

        final_reply = fallback_reply
        if hasattr(agent, "get_state"):
            state = agent.get_state(config)
            values = getattr(state, "values", None)
            if isinstance(values, dict):
                for msg in reversed(values.get("messages", [])):
                    if isinstance(msg, AIMessage) and not msg.tool_calls:
                        text = _extract_reply_text(msg).strip()
                        if text:
                            final_reply = text
                            break

        return ChatResponse(
            status="ok",
            thread_id=thread_id,
            reply=final_reply,
            tools_called=tools_called,
        )

    @app.post("/chat", response_model=ChatResponse)
    def post_chat(req: ChatRequest) -> ChatResponse:
        """Process one customer message on thread_id with all guardrails and logs active."""
        return _run_step(
            thread_id=req.thread_id,
            payload={"messages": [HumanMessage(content=req.message)]},
        )

    @app.post("/approve", response_model=ChatResponse)
    def post_approve(req: ApprovalRequest) -> ChatResponse:
        """Approve or reject a paused refund on thread_id, log decision, and resume chat."""
        pending = pending_by_thread.get(req.thread_id)
        if not pending:
            raise HTTPException(
                status_code=409,
                detail=f"No pending approval found for thread '{req.thread_id}'.",
            )

        decisions: list[dict[str, Any]] = []
        for action in pending:
            tool_name = str(action.get("name", "issue_refund"))
            log_event(
                resolved_log_path,
                "approval",
                level="INFO",
                thread_id=req.thread_id,
                tool=tool_name,
                decision=req.decision,
                reason=req.reason.strip(),
            )
            if req.decision == "approve":
                decisions.append({"type": "approve"})
            else:
                decisions.append(
                    {
                        "type": "reject",
                        "message": req.reason.strip() or "Refund request was rejected by staff.",
                    }
                )

        pending_by_thread.pop(req.thread_id, None)
        return _run_step(
            thread_id=req.thread_id,
            payload=Command(resume={"decisions": decisions}),
        )

    @app.get("/tickets")
    def get_tickets() -> list[dict[str, Any]]:
        """Return all support tickets recorded in this store."""
        return active_store.list_tickets()

    @app.get("/refunds")
    def get_refunds() -> list[dict[str, Any]]:
        """Return all refunds recorded in this store."""
        return active_store.list_refunds()

    @app.get("/logs/summary")
    def get_logs_summary() -> dict[str, int]:
        """Return the 8-counter log summary for this server's log file."""
        return summarize_logs(resolved_log_path)

    @app.get("/products")
    def get_products(q: str = "", category: str = "") -> list[dict[str, Any]]:
        """Return read-only catalog products filtered by optional category and search query."""
        needle = q.strip().lower()
        cat = category.strip().lower()
        items: list[dict[str, Any]] = []
        for product in active_store._products:
            prod_cat = str(product.get("category", "")).lower()
            if cat and cat != "all" and prod_cat != cat:
                continue
            if needle:
                name = str(product.get("name", "")).lower()
                sku = str(product.get("sku", "")).lower()
                if needle not in name and needle not in sku:
                    continue
            items.append(
                {
                    "sku": str(product["sku"]),
                    "name": str(product["name"]),
                    "category": str(product["category"]),
                    "price": int(product["price"]),
                    "in_stock": bool(product["in_stock"]),
                }
            )
        return items

    if FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

        @app.get("/", include_in_schema=False)
        def get_frontend_index() -> FileResponse:
            """Serve the QuickBasket Support Copilot web UI."""
            return FileResponse(FRONTEND_DIR / "index.html")

    return app


def get_app() -> FastAPI:
    """ASGI factory entrypoint (`uv run uvicorn copilot.api:get_app --factory`)."""
    return create_app(model=get_model())
