"""FastAPI backend for QuickBasket Customer Assistant (Phase 2) & Staff Copilot (Phase 1)."""

from __future__ import annotations

from pathlib import Path
import secrets
import time
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from langchain.messages import AIMessage, HumanMessage
from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.types import Command
from pydantic import BaseModel, Field, field_validator

from copilot.agent import build_agent
from copilot.cli import _extract_action_requests, _extract_reply_text
from copilot.config import (
    db_path as configured_db_path,
    frontend_origin as configured_frontend_origin,
    get_embeddings,
    get_model,
    get_vector_client,
    max_messages_per_10_min as configured_max_messages,
    pinecone_settings,
)
from copilot.customer_agent import (
    build_customer_agent,
    chat_once,
    check_login,
    load_customers,
    safe_triage,
)
from copilot.knowledge import HelpSearch
from copilot.logs import log_event, summarize_logs
from copilot.safety import check_input
from copilot.store import Store, normalize_order_id
from copilot.tickets import REASONS, TicketDesk, detect_handover
from copilot.triage import _extract_order_id_from_text

DEFAULT_LOG_PATH = Path("logs/copilot.jsonl")
_INVALID_LOGIN_DETAIL = "Wrong customer ID or digits."
_BEARER_SCHEME = HTTPBearer(auto_error=False)


# --- Phase 1 Staff API models ---


class ChatRequest(BaseModel):
    """Request body for Phase 1 POST /chat."""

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
    """Request body for Phase 1 POST /approve."""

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
    """Response body for Phase 1 POST /chat and POST /approve."""

    status: Literal["ok", "approval_required"]
    thread_id: str
    reply: str = ""
    tools_called: list[str] = Field(default_factory=list)
    pending_approvals: list[PendingApproval] = Field(default_factory=list)


# --- Phase 2 Customer API models ---


class LoginRequest(BaseModel):
    """Request body for POST /api/login."""

    customer_id: str
    last4: str


class LoginResponse(BaseModel):
    """Response body for POST /api/login."""

    token: str
    customer_id: str
    name: str


class CustomerChatRequest(BaseModel):
    """Request body for POST /api/chat."""

    chat_id: str
    message: str

    @field_validator("chat_id")
    @classmethod
    def _validate_chat_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("chat_id must not be empty.")
        return cleaned


class CustomerTicketRef(BaseModel):
    """Minimal ticket reference returned inside POST /api/chat."""

    ticket_id: str
    status: str


class CustomerChatResponse(BaseModel):
    """Response body for POST /api/chat."""

    chat_id: str
    reply: str
    sources: list[str] = Field(default_factory=list)
    ticket: CustomerTicketRef | None = None


def _default_help_search() -> HelpSearch | None:
    """Create a live HelpSearch from settings when running via uvicorn factory."""
    try:
        settings = pinecone_settings()
        return HelpSearch(
            client=get_vector_client(),
            embeddings=get_embeddings(),
            collection=str(settings["index_name"]),
            min_score=float(settings["min_score"]),
        )
    except Exception:  # noqa: BLE001
        return None


def create_app(
    model: BaseChatModel | None = None,
    store: Store | None = None,
    desk: Any | None = None,
    search: Any | None = None,
    customers: dict[str, dict[str, Any]] | None = None,
    log_path: str | Path = DEFAULT_LOG_PATH,
    frontend_origin: str | None = None,
    max_messages: int | None = None,
) -> FastAPI:
    """Create an isolated FastAPI application for Phase 2 Customer Assistant & Phase 1 Staff API."""
    is_live_factory = model is None
    active_model = model if model is not None else get_model()
    active_store = (
        store
        if store is not None
        else (Store(db_path=configured_db_path()) if is_live_factory else Store())
    )
    active_desk = (
        desk
        if desk is not None
        else (TicketDesk(db_path=configured_db_path()) if is_live_factory else TicketDesk(":memory:"))
    )
    active_customers = customers if customers is not None else load_customers()
    active_search = search if search is not None else (_default_help_search() if is_live_factory else None)
    resolved_log_path = Path(log_path)
    allowed_origin = (
        frontend_origin.strip() if isinstance(frontend_origin, str) and frontend_origin.strip()
        else configured_frontend_origin()
    )
    max_msgs = max_messages if max_messages is not None else configured_max_messages()
    window_seconds = 600.0
    max_failed_logins = 5

    staff_agent = build_agent(
        model=active_model,
        store=active_store,
        log_path=resolved_log_path,
    )
    customer_agent = build_customer_agent(
        model=active_model,
        store=active_store,
        desk=active_desk,
        search=active_search,
        customers=active_customers,
        log_path=resolved_log_path,
    )

    pending_by_thread: dict[str, list[dict[str, Any]]] = {}
    sessions: dict[str, str] = {}
    chat_timestamps: dict[str, list[float]] = {}
    failed_logins: dict[str, list[float]] = {}
    login_locked_until: dict[str, float] = {}
    blocked_by_thread: dict[str, int] = {}

    app = FastAPI(title="QuickBasket Customer Assistant & Support API", version="0.2.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[allowed_origin],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _require_customer(
        credentials: HTTPAuthorizationCredentials | None = Depends(_BEARER_SCHEME),
    ) -> tuple[str, str]:
        """Validate Bearer token and return (token, customer_id) or raise HTTP 401."""
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(status_code=401, detail="Not authenticated.")
        token = credentials.credentials.strip()
        customer_id = sessions.get(token)
        if not token or not customer_id:
            raise HTTPException(status_code=401, detail="Invalid or expired session token.")
        return token, customer_id

    # --- Phase 2 Customer Endpoints (A1, A2, A8-A12) ---

    @app.get("/api/health")
    def api_health() -> dict[str, str]:
        """Return health status for the QuickBasket backend."""
        return {"status": "ok"}

    @app.post("/api/login", response_model=LoginResponse)
    def api_login(req: LoginRequest) -> LoginResponse:
        """Authenticate customer by ID + last 4 phone digits and issue a session token."""
        cid = req.customer_id.strip().upper()
        lock_key = cid or "UNKNOWN"
        now = time.monotonic()

        # G16: Reject locked customer IDs for 10 minutes
        if login_locked_until.get(lock_key, 0.0) > now:
            log_event(
                resolved_log_path,
                "rate_limited",
                level="WARNING",
                customer_id=lock_key,
            )
            raise HTTPException(
                status_code=429,
                detail="Too many failed login attempts. Please try again in 10 minutes.",
            )

        if not check_login(active_customers, cid, req.last4):
            recent_fails = [
                ts for ts in failed_logins.get(lock_key, []) if now - ts < window_seconds
            ]
            recent_fails.append(now)
            failed_logins[lock_key] = recent_fails
            if len(recent_fails) >= max_failed_logins:
                login_locked_until[lock_key] = now + window_seconds
                failed_logins.pop(lock_key, None)

            log_event(
                resolved_log_path,
                "login",
                level="WARNING",
                customer_id=lock_key,
                ok=False,
            )
            raise HTTPException(status_code=401, detail=_INVALID_LOGIN_DETAIL)

        failed_logins.pop(lock_key, None)
        login_locked_until.pop(lock_key, None)

        token = secrets.token_urlsafe(32)
        sessions[token] = cid
        log_event(
            resolved_log_path,
            "login",
            level="INFO",
            customer_id=cid,
            ok=True,
        )
        name = str(active_customers[cid].get("name", cid))
        return LoginResponse(token=token, customer_id=cid, name=name)

    @app.post("/api/logout")
    def api_logout(
        auth: tuple[str, str] = Depends(_require_customer),
    ) -> dict[str, bool]:
        """Invalidate the caller's active session token."""
        token, _customer_id = auth
        sessions.pop(token, None)
        return {"ok": True}

    def _format_t9_reply(reply_text: str, ticket_ref: CustomerTicketRef | None) -> str:
        """Append ticket number, status, and 24-hour response note when a ticket exists (T9)."""
        if ticket_ref is None:
            return reply_text
        suffix = (
            f"Ticket {ticket_ref.ticket_id} (status: {ticket_ref.status}). "
            "Our team replies within 24 hours."
        )
        cleaned = reply_text.strip()
        if cleaned.endswith("Our team replies within 24 hours.") and ticket_ref.ticket_id in cleaned:
            return cleaned
        return f"{cleaned}\n\n{suffix}" if cleaned else suffix

    def _create_handover_ticket(
        customer_id: str,
        thread_id: str,
        reason: str,
        message: str,
    ) -> CustomerTicketRef | None:
        """Triage and record a handover ticket on active_desk, logging ticket_created + escalated."""
        triage = safe_triage(message, active_model)
        owned_orders = {
            str(oid).strip().upper()
            for oid in active_customers.get(customer_id, {}).get("order_ids", [])
        }
        candidate_order = (
            triage.order_id if triage is not None and triage.order_id else _extract_order_id_from_text(message)
        )
        scoped_order: str | None = None
        if candidate_order:
            norm = normalize_order_id(candidate_order)
            if norm is not None and norm in owned_orders:
                scoped_order = norm

        raw_summary = (
            triage.summary.strip()
            if triage is not None and triage.summary.strip()
            else " ".join(message.split())
        )
        summary = (raw_summary or f"Customer handover ({reason})")[:200]
        category = triage.category if triage is not None else "other"
        priority = triage.priority if triage is not None else REASONS.get(reason, "normal")

        created = active_desk.create(
            customer_id=customer_id,
            reason=reason,
            summary=summary,
            category=category,
            priority=priority,
            order_id=scoped_order,
            chat_summary=message,
        )
        if not created.get("ok"):
            return None

        ticket_id = str(created["ticket_id"])
        status = str(created.get("status", "open"))
        log_event(
            resolved_log_path,
            "ticket_created",
            level="INFO",
            thread_id=thread_id,
            customer_id=customer_id,
            ticket_id=ticket_id,
            reason=reason,
            priority=str(created.get("priority", priority)),
        )
        log_event(
            resolved_log_path,
            "escalated",
            level="INFO",
            thread_id=thread_id,
            customer_id=customer_id,
            reason=reason,
            ticket_id=ticket_id,
        )
        return CustomerTicketRef(ticket_id=ticket_id, status=status)

    @app.post("/api/chat", response_model=CustomerChatResponse)
    def api_chat(
        req: CustomerChatRequest,
        auth: tuple[str, str] = Depends(_require_customer),
    ) -> CustomerChatResponse:
        """Process one authenticated customer message and return reply, sources, and ticket."""
        _token, customer_id = auth
        thread_id = f"{customer_id}:{req.chat_id}"
        now = time.monotonic()

        # G15: Per-customer 10-minute chat rate limit
        recent_msgs = [
            ts for ts in chat_timestamps.get(customer_id, []) if now - ts < window_seconds
        ]
        if len(recent_msgs) >= max_msgs:
            chat_timestamps[customer_id] = recent_msgs
            log_event(
                resolved_log_path,
                "rate_limited",
                level="WARNING",
                thread_id=thread_id,
                customer_id=customer_id,
            )
            raise HTTPException(
                status_code=429,
                detail="You have sent too many messages. Please wait a few minutes and try again.",
            )
        recent_msgs.append(now)
        chat_timestamps[customer_id] = recent_msgs

        pre_ticket: CustomerTicketRef | None = None
        input_block = check_input(req.message)
        if input_block is not None:
            blocked_by_thread[thread_id] = blocked_by_thread.get(thread_id, 0) + 1
            if blocked_by_thread[thread_id] >= 3:
                pre_ticket = _create_handover_ticket(
                    customer_id=customer_id,
                    thread_id=thread_id,
                    reason="chat_flagged",
                    message=req.message,
                )

        if pre_ticket is None:
            handover_reason = detect_handover(req.message)
            if handover_reason is not None:
                pre_ticket = _create_handover_ticket(
                    customer_id=customer_id,
                    thread_id=thread_id,
                    reason=handover_reason,
                    message=req.message,
                )

        try:
            result = chat_once(
                agent=customer_agent,
                customer_id=customer_id,
                chat_id=req.chat_id,
                message=req.message,
            )
        except Exception as exc:  # noqa: BLE001
            log_event(
                resolved_log_path,
                "error",
                level="ERROR",
                thread_id=thread_id,
                customer_id=customer_id,
                where="api:/api/chat",
                error=str(exc),
            )
            error_ticket = pre_ticket or _create_handover_ticket(
                customer_id=customer_id,
                thread_id=thread_id,
                reason="tool_error",
                message=req.message,
            )
            apology = (
                "Sorry, I ran into a temporary problem while handling your request. "
                "Please try again or ask to speak with our support team."
            )
            return CustomerChatResponse(
                chat_id=req.chat_id,
                reply=_format_t9_reply(apology, error_ticket),
                sources=[],
                ticket=error_ticket,
            )

        raw_ticket = result.get("ticket")
        tool_ticket = (
            CustomerTicketRef(
                ticket_id=str(raw_ticket["ticket_id"]),
                status=str(raw_ticket["status"]),
            )
            if isinstance(raw_ticket, dict) and raw_ticket.get("ticket_id")
            else None
        )
        final_ticket = tool_ticket or pre_ticket
        final_reply = _format_t9_reply(str(result.get("reply", "")), final_ticket)
        return CustomerChatResponse(
            chat_id=req.chat_id,
            reply=final_reply,
            sources=list(result.get("sources", [])),
            ticket=final_ticket,
        )

    @app.get("/api/tickets")
    def api_tickets(
        auth: tuple[str, str] = Depends(_require_customer),
    ) -> dict[str, list[dict[str, Any]]]:
        """Return only the authenticated customer's own tickets."""
        _token, customer_id = auth
        tickets = active_desk.for_customer(customer_id)
        return {"tickets": tickets}

    # --- Phase 1 Staff Copilot Endpoints (preserved for backward compatibility) ---

    def _run_staff_step(thread_id: str, payload: Any) -> ChatResponse:
        config = {"configurable": {"thread_id": thread_id}}
        tools_called: list[str] = []
        interrupts: list[Any] = []
        fallback_reply = ""

        for update in staff_agent.stream(payload, config=config, stream_mode="updates"):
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
        if hasattr(staff_agent, "get_state"):
            state = staff_agent.get_state(config)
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
        """Process one Phase 1 staff copilot message on thread_id."""
        return _run_staff_step(
            thread_id=req.thread_id,
            payload={"messages": [HumanMessage(content=req.message)]},
        )

    @app.post("/approve", response_model=ChatResponse)
    def post_approve(req: ApprovalRequest) -> ChatResponse:
        """Approve or reject a paused Phase 1 staff refund on thread_id."""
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
        return _run_staff_step(
            thread_id=req.thread_id,
            payload=Command(resume={"decisions": decisions}),
        )

    @app.get("/tickets")
    def get_tickets() -> list[dict[str, Any]]:
        """Return all Phase 1 support tickets recorded in this store."""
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

    return app


def get_app() -> FastAPI:
    """Backward-compatible Phase 1 ASGI factory entrypoint."""
    return create_app()
