# Plan: Tickets, handover and staff desk

- Spec: specs/06-tickets/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Add SQLite persistence to `Store` (optional `db_path`) and build `copilot/tickets.py` around Python's standard `sqlite3` module so tickets and refunds survive restarts with zero extra packages. Reuse Phase 1's `safety.mask_pii` for chat summary masking and `triage.triage_message` / safety & legal patterns for deterministic handover detection (`detect_handover`) and automatic ticket triage (`X4`, `T6`). Wire `TicketDesk` and pre-agent handover detection + T9 confirmation formatting into `copilot/api.py` and `copilot/customer_agent.py`, and add the `staff` command group to `copilot/cli.py`.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/tickets.py` | new | `REASONS`, `STATUSES`, `MOVES`, `detect_handover`, `TicketDesk`, `approve_refund_ticket`, `reject_refund_ticket` |
| `copilot/store.py` | changed | Add optional `db_path` parameter to `Store.__init__` to persist and reload refunds and Phase 1 tickets in SQLite |
| `copilot/customer_agent.py` | changed | Triage new tickets created via `create_ticket` (with safe fallback on error), log `escalated` and `ticket_created` with priority |
| `copilot/api.py` | changed | Wire default `TicketDesk` / `Store(db_path=...)`, pre-agent `detect_handover` + triage + T7 dedup + T9 reply suffix + `chat_flagged` & `tool_error` handovers |
| `copilot/cli.py` | changed | Add `staff` subcommands (`tickets`, `ticket`, `reply`, `status`, `approve`, `reject`) with `ticket_updated` / `refund_paid` logging |
| `tests/test_tickets.py` | new | 14+ offline tests covering T1–T13, X3, X4 with `tmp_path` SQLite, `:memory:`, `ScriptedChatModel`, and `TestClient` |

## 3. Data
SQLite tables:
- `tickets`: `ticket_id` (PK), `customer_id`, `order_id`, `category`, `priority`, `status`, `reason`, `summary`, `chat_summary`, `created_at`, `updated_at`, `staff_reply`, `internal_note`, `sku`, `amount`, `refund_reason`
- `store_refunds` & `store_tickets` in `copilot/store.py`: persist Phase 1/2 refunds (`refund_id`, `order_id`, `sku`, `reason`, `amount`) and Phase 1 tickets when `db_path` is provided.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `Store(data_dir="data", today=None, db_path=None)` | optional SQLite path | Persistent store when `db_path` set | X3, T1, R13 |
| `detect_handover(text)` | customer message | `"safety"`, `"legal"`, `"asked_for_human"`, or `None` | T4, T5, R21, R22 |
| `TicketDesk(db_path=":memory:")` | SQLite path | Persistent ticket desk | T1, T2 |
| `desk.create(...)` | customer, reason, summary, ... | `{"ok", "ticket_id", "status", "existing"}` or `{"ok": False, "error"}` | T2, T4, T6, T7 |
| `desk.get(ticket_id)` | ticket ID | Full T2 ticket dict or `None` | T2, T11 |
| `desk.for_customer(customer_id)` | customer ID | Customer-safe ticket list (no `internal_note`) | T10, T13 |
| `desk.open_tickets()` | none | Open tickets sorted urgent-first, oldest-first | T11 |
| `desk.set_status(ticket_id, status)` | ticket ID, status | `{"ok": True}` or `{"ok": False, "error"}` | T3 |
| `desk.reply(ticket_id, text)` | ticket ID, reply text | Saves reply, sets `waiting_on_customer` | T11 |
| `desk.add_note(ticket_id, text)` | ticket ID, note text | Appends to internal note | T2, T7 |
| `approve_refund_ticket(desk, store, ticket_id)` | desk, store, ticket ID | Re-checks rules, pays & resolves or refuses | T8, T11, R14 |
| `reject_refund_ticket(desk, ticket_id, reason)` | desk, ticket ID, reason | Saves reply with reason & resolves | T11 |

## 5. Screens
Terminal CLI (`python -m copilot.cli staff ...`):
- `staff tickets` — table of open tickets (urgent first, oldest first)
- `staff ticket T-0001` — full ticket details including chat summary, internal note, and refund info
- `staff reply T-0001 "message"` — saves staff reply and moves status to `waiting_on_customer`
- `staff status T-0001 resolved` — updates ticket status under T3
- `staff approve T-0001` / `staff reject T-0001 "reason"` — approves or rejects a refund ticket

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_T1_X3_store_and_desk_persist_across_restart_and_block_duplicate_refund` | T1-a, X3-a | `tests/test_tickets.py` |
| `test_T2_ticket_fields_pii_masked_and_chat_summary_capped` | T2-a | `tests/test_tickets.py` |
| `test_T3_status_transitions_allowed_and_blocked` | T3-a | `tests/test_tickets.py` |
| `test_T4_T5_detect_handover_order_and_human_phrases` | T4-a, T5-a | `tests/test_tickets.py` |
| `test_T6_X4_priority_keeps_higher_and_triage_failure_never_loses_ticket` | T6-a, X4-a | `tests/test_tickets.py` |
| `test_T7_dedup_open_ticket_by_order_or_reason_and_new_after_closed` | T7-a, edge case | `tests/test_tickets.py` |
| `test_T8_refund_tiers_under_1000_paid_over_1000_ticket_ineligible_refused` | T8-a | `tests/test_tickets.py` |
| `test_T9_api_chat_handover_returns_ticket_and_24h_reply_note` | T9-a | `tests/test_tickets.py` |
| `test_T10_T13_customer_view_hides_internal_notes_and_other_customers` | T10-a, T13-a | `tests/test_tickets.py` |
| `test_T11_open_tickets_sorted_urgent_then_oldest_and_reply_status` | T11-a | `tests/test_tickets.py` |
| `test_T11_approve_and_reject_refund_ticket_rechecks_rules` | T11-a, edge cases | `tests/test_tickets.py` |
| `test_T11_cli_staff_commands_end_to_end` | T11-a | `tests/test_tickets.py` |
| `test_T12_logs_emit_ticket_and_refund_events` | T12-a | `tests/test_tickets.py` |

## 7. Risks
- **Shared SQLite file between `Store` and `TicketDesk`:** Both classes may point to the same `db/quickbasket.db` file. Use distinct table names (`tickets` vs `store_refunds`/`store_tickets`) and short-lived transactions (`with sqlite3.connect(...)`) so there are no lock conflicts.
- **Triage calling the chat model in tests:** `ScriptedChatModel` supports `with_structured_output` or may not have a scripted triage reply in unrelated tests. Wrap `triage_message` in `try/except` per TECH-REQUIREMENTS-PHASE-2 §5 ("If triage fails, the ticket keeps the reason's defaults: a ticket is never lost because of triage") so existing Feature 5 tests stay 100% green.
