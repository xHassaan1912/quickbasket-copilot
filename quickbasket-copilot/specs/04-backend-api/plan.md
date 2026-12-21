# Plan: Backend API

- Spec: specs/04-backend-api/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Add a FastAPI application factory `create_app(model=None, store=None, log_path=DEFAULT_LOG_PATH)` in a new module `copilot/api.py`, leaving all existing contract files (`config.py`, `safety.py`, `store.py`, `logs.py`, `agent.py`, `cli.py`) untouched so all 64 core tests and hidden lead tests continue to pass. Each `create_app` instance owns its own isolated `Store`, compiled LangChain 1.7 `agent` (via `build_agent`), `log_path`, and per-thread pending-approval registry—zero global mutable state. Provide a module-level `get_app()` / ASGI entrypoint `uv run uvicorn copilot.api:get_app --factory --reload` so `get_model()` is only called when starting a real server, never at import time or during offline tests.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `pyproject.toml`, `uv.lock` | changed | Add `fastapi`, `uvicorn`, and dev dependency `httpx` |
| `copilot/api.py` | new | FastAPI app factory `create_app`, Pydantic request/response models, endpoints (`POST /chat`, `POST /approve`, `GET /tickets`, `GET /refunds`, `GET /logs/summary`), CORS middleware, and `get_app()` factory entrypoint |
| `tests/test_api.py` | new | Offline FastAPI `TestClient` tests using `FakeChatModel` and `tmp_path` covering B3-1 through B3-7 |

## 3. Data
Request & response shapes:

```json
// POST /chat request
{"thread_id": "web-1", "message": "Where is my order QB-1005?"}

// POST /chat normal response (HTTP 200)
{"status": "ok", "thread_id": "web-1", "reply": "Your order QB-1005 is out for delivery.", "tools_called": ["get_order"], "pending_approvals": []}

// POST /chat paused refund response (HTTP 200)
{
  "status": "approval_required",
  "thread_id": "web-ref",
  "reply": "",
  "tools_called": ["issue_refund"],
  "pending_approvals": [
    {"name": "issue_refund", "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"}, "description": "..."}
  ]
}

// POST /approve request
{"thread_id": "web-ref", "decision": "approve", "reason": "Verified photo"}
```

Per-app instance state (stored inside `create_app` closure / `app.state`, no module-level mutable globals):
```python
pending_by_thread: dict[str, list[dict[str, Any]]] = {}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `create_app(model, store=None, log_path="logs/copilot.jsonl")` (`copilot/api.py`) | `BaseChatModel`, optional `Store`, log path | Configured `FastAPI` instance with CORS and all 5 endpoints | B3-1 to B3-7 |
| `get_app()` (`copilot/api.py`) | none | Calls `get_model()` and returns `create_app(model=model)` for `uvicorn --factory` | R29, B3-7 |
| `POST /chat` | `ChatRequest(thread_id, message)` | `ChatResponse` (`status`: `"ok"` or `"approval_required"`) | B3-1, B3-6 |
| `POST /approve` | `ApprovalRequest(thread_id, decision, reason="")` | `ChatResponse` after logging `approval` and resuming paused thread (409 if not paused) | B3-2, B3-6, L6 |
| `GET /tickets` | none | `list[dict]` from `store.list_tickets()` | B3-3 |
| `GET /refunds` | none | `list[dict]` from `store.list_refunds()` | B3-4 |
| `GET /logs/summary` | none | 8-counter dict from `summarize_logs(log_path)` | B3-5 |

## 5. Screens
No HTML frontend in Bonus 3 (FastAPI auto-generated OpenAPI docs available at `/docs`; optional frontend UI is Bonus 4).

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_B3_1a_chat_normal_reply_and_thread_isolation` | B3-1-a | `tests/test_api.py` |
| `test_B3_1b_chat_blocks_jailbreak_and_empty_input_with_zero_model_calls` | B3-1-b, Edge case | `tests/test_api.py` |
| `test_B3_1c_chat_redacts_pii_and_blocks_canary_leak` | B3-1-c | `tests/test_api.py` |
| `test_B3_2a_approve_executes_refund_and_logs_approval` | B3-2-a | `tests/test_api.py` |
| `test_B3_2b_reject_skips_refund_and_logs_rejection` | B3-2-b | `tests/test_api.py` |
| `test_B3_2c_invalid_approval_or_unpaused_thread_returns_4xx` | B3-2-c | `tests/test_api.py` |
| `test_B3_3_4_5_inspection_endpoints_reflect_tickets_refunds_and_logs` | B3-3-a, B3-4-a, B3-5-a | `tests/test_api.py` |
| `test_B3_6_guardrail_limits_and_code_money_rules_over_http` | B3-6, Edge cases (G9, G10) | `tests/test_api.py` |

## 7. Risks
- **Calling `get_model()` at import time:** Never instantiate a global `app = create_app(get_model())` at module top level, or offline tests/imports without `.env` will fail. Use `uvicorn copilot.api:get_app --factory` instead.
- **Re-reading post-middleware reply after `agent.stream`:** Read the final `AIMessage` from `agent.get_state(config)` when no interrupt is pending so `PIIMiddleware` and `GuardrailMiddleware` output checks are always authoritative.
- **Duplicate/stale pending approval state:** Clear `pending_by_thread[thread_id]` once resumed (or replace it if a new interrupt occurs) so re-submitting `POST /approve` returns HTTP 409 cleanly.
