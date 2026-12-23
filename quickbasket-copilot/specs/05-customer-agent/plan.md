# Plan: Customer agent and backend

- Spec: specs/05-customer-agent/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Implement `copilot/customer_agent.py` using LangChain 1.x `create_agent(..., context_schema=CustomerContext)` and `ToolRuntime[CustomerContext]` so all 8 customer tools read `runtime.context.customer_id` exclusively. Reuse Phase 1 guardrails (`GuardrailMiddleware`, 4× `PIIMiddleware`, `ModelCallLimitMiddleware(run_limit=8)`, `ToolErrorMiddleware`) plus `ToolCallLimitMiddleware(tool_name="request_refund", thread_limit=2, exit_behavior="end")` and a customer-scoped `CustomerLoggingMiddleware` that writes `customer_id` on every event without ever logging session tokens. Update `copilot/api.py` so `create_app(...)` matches the exact Phase 2 factory signature (`uvicorn copilot.api:create_app --factory --reload`), enforces single-origin CORS (`FRONTEND_ORIGIN`), serves all Phase 2 `/api/*` endpoints, and keeps Phase 1 staff routes and tests intact.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/customer_agent.py` | new | `load_customers`, `check_login`, `CustomerContext`, `CUSTOMER_TOOL_NAMES`, `build_customer_agent`, `chat_once` |
| `copilot/api.py` | changed | Phase 2 `create_app` factory signature, strict `FRONTEND_ORIGIN` CORS, `/api/health`, `/api/login`, `/api/logout`, `/api/chat`, `/api/tickets`, keeping Phase 1 routes green |
| `tests/test_customer_agent.py` | new | 11 offline tests covering A1–A12 with `ScriptedChatModel`, `fake_embeddings()`, `memory_pinecone()`, and `TestClient` |
| `tests/test_frontend.py` | changed | Pass `frontend_origin="http://127.0.0.1:3000"` in `_make_client` so Phase 1 Bonus 4 CORS test works under strict single-origin A10 CORS |

## 3. Data
Customer record (`data/customers.json`):
```json
{"customer_id": "C-101", "name": "Ayesha Siddiqui", "phone": "0300-1234567", "area": "Gulshan-e-Iqbal", "order_ids": ["QB-1001"]}
```
`chat_once` return dict:
```python
{"reply": "Delivery fee is Rs 150 (From: Delivery times and fees › Delivery fee).", "sources": ["Delivery times and fees › Delivery fee"], "ticket": None}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `load_customers(path="data/customers.json")` | file path | `dict[str, dict[str, Any]]` keyed by uppercase `customer_id` | A1, A3 |
| `check_login(customers, customer_id, last4)` | customers dict, ID, 4 digits | `bool` | A1 |
| `CustomerContext` | `customer_id: str` | Dataclass injected via `context_schema` | A3, A7 |
| `build_customer_agent(model, store, desk, search, customers, checkpointer=None, log_path="logs/copilot.jsonl")` | deps | LangChain 1.x agent with 8 tools & guardrails | A4, A5, A6, A7, A11, A12 |
| `chat_once(agent, customer_id, chat_id, message)` | agent, IDs, text | `{"reply", "sources", "ticket"}` with thread `f"{customer_id}:{chat_id}"` | A6, A9 |
| `create_app(model=None, store=None, desk=None, search=None, customers=None, log_path="logs/copilot.jsonl", frontend_origin=None, max_messages=None)` | optional overrides | FastAPI app with `/api/*` + Phase 1 routes | A1, A2, A8, A9, A10, A11, A12 |

## 5. Screens
Swagger UI at `http://localhost:8000/docs` for testing `GET /api/health`, `POST /api/login`, `Authorize` (Bearer token), `POST /api/chat`, `GET /api/tickets`, and `POST /api/logout`.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_A1_load_customers_and_check_login_uniform_401` | A1-a, edge cases | `tests/test_customer_agent.py` |
| `test_A2_login_token_auth_and_logout_invalidation` | A2-a | `tests/test_customer_agent.py` |
| `test_A3_A7_order_tools_scoped_to_session_customer_and_hide_others` | A3-a, A7-a | `tests/test_customer_agent.py` |
| `test_A4_customer_agent_exposes_exact_8_tools` | A4-a | `tests/test_customer_agent.py` |
| `test_A5_customer_prompt_rules_and_no_policies_dump` | A5-a | `tests/test_customer_agent.py` |
| `test_A6_chat_memory_isolated_by_customer_and_chat_id` | A6-a | `tests/test_customer_agent.py` |
| `test_A8_A9_api_health_and_chat_returns_reply_sources_ticket` | A8-a, A9-a | `tests/test_customer_agent.py` |
| `test_A10_protected_routes_require_token_and_strict_cors` | A10-a | `tests/test_customer_agent.py` |
| `test_A11_broken_tool_or_search_never_crashes_backend` | A11-a | `tests/test_customer_agent.py` |
| `test_A12_logs_include_customer_id_and_never_log_tokens` | A12-a | `tests/test_customer_agent.py` |
| `test_A8_create_app_factory_supports_phase2_signature` | A8 | `tests/test_customer_agent.py` |

## 7. Risks
- **Extracting sources/tickets only from the current turn:** Track the pre-turn message count in `agent.get_state(config)` inside `chat_once` so earlier turns' `search_help` or `create_ticket` tool messages are never re-reported on subsequent turns.
- **Strict CORS vs Phase 1 `test_frontend.py`:** `test_frontend.py` sends `Origin: http://127.0.0.1:3000`; passing `frontend_origin="http://127.0.0.1:3000"` in `test_frontend.py`'s `_make_client` keeps Phase 1 tests green while enforcing strict single-origin CORS (`FRONTEND_ORIGIN`) in `copilot/api.py`.
