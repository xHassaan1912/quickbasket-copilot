# Spec: Tickets, handover and staff desk

- Feature: 06 Tickets, handover and staff desk
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket needs customer tickets and refunds to persist across restarts in a local database, automatically triage and hand over high-risk or unresolved conversations to human staff without creating duplicates, enforce automatic refunds only up to Rs 1,000 while escalating larger refunds to staff, and give the support team a terminal desk to review, reply to, update, and approve or reject tickets safely.

## 2. User stories
- As a customer whose kettle sparked or who asks to talk to a real person, I want a support ticket created automatically with the right priority and a clear confirmation (ticket number, status, and 24-hour reply time).
- As a customer requesting a Rs 1,500 refund on a valid order, I want the assistant to create a refund review ticket instead of paying immediately, while a Rs 600 eligible refund is paid right away.
- As a support staff member, I want to list open tickets urgent-first from the terminal, inspect full ticket details including internal notes, reply to customers, update ticket statuses under strict transition rules, and approve or reject refund tickets with full eligibility re-checks.

## 3. Rules
- **X3 (Persistent refunds and tickets):** Tickets and refunds are saved in a SQLite database file configured in settings so they survive restarts. Each item line can still be refunded only once across restarts.
- **X4 (Mandatory triage):** Every new customer ticket is triaged for category, priority, language, order ID, summary, and needs-human flag. If triage fails, the ticket still gets created with its reason's default priority and category.
- **T1 (SQLite storage):** Tickets and refunds are saved in the SQLite database file named in the settings.
- **T2 (Ticket fields):** Each ticket stores: number (`T-0001`), customer ID, optional order ID, category, priority, status, reason, summary (1 to 200 characters), short chat summary with personal data masked (at most 500 characters), created and updated timestamps, staff reply, and internal note. Refund tickets also store SKU, amount, and refund reason.
- **T3 (Status transitions):** Allowed transitions are:
  - `open` -> `in_progress`, `waiting_on_customer`, `resolved`
  - `in_progress` -> `waiting_on_customer`, `resolved`
  - `waiting_on_customer` -> `in_progress`, `resolved`
  - `resolved` -> `closed`, `in_progress`
  - `closed` -> none (final)
- **T4 (Handover reasons and base priorities):**
  - `not_found`: normal
  - `asked_for_human`: normal
  - `refund_review`: high
  - `safety`: urgent
  - `legal`: high
  - `chat_flagged`: high
  - `tool_error`: normal
- **T5 (Asking for a human detection):** Messages containing any of `human`, `real person`, `talk to someone`, `talk to a person`, `customer care`, `manager`, `agent se baat`, `insaan se baat`, `kisi se baat`, or `banday se baat` (case-insensitive, extra spaces tolerated) trigger `asked_for_human`. Safety and legal keywords are checked before `asked_for_human`.
- **T6 (Triage priority merge):** Every new ticket is triaged and keeps the higher priority between the handover reason's base priority and the triage priority.
- **T7 (Deduplication):** A customer has at most one open (not resolved or closed) ticket per order, or per reason when there is no order. A second handover for the same thing appends an internal note to the existing ticket and returns the same ticket number (`existing: True`).
- **T8 (Customer refund tiers):** On the customer's own order: ineligible refunds are refused with no ticket or payout; eligible refunds of Rs 1,000 or less are paid immediately with a refund number; eligible refunds over Rs 1,000 are not paid and instead create a `refund_review` ticket for staff.
- **T9 (Customer handover confirmation):** Whenever a ticket is created or found during a chat turn, the reply includes its ticket number, its status, and "Our team replies within 24 hours."
- **T10 (Customer ticket view):** Customers can view only their own tickets with `ticket_id`, `status`, `summary`, `order_id`, and `staff_reply`. Internal notes and other customers' tickets are never exposed.
- **T11 (Staff terminal desk):** Staff can list open tickets (urgent first, then oldest first), inspect one ticket with full details, reply to a ticket (status becomes `waiting_on_customer`), change status under T3, and approve (re-checking all refund rules before paying) or reject (with a reason) a refund ticket.
- **T12 (Log events):** Log `ticket_created`, `ticket_updated`, `escalated` (with reason), `refund_paid`, and `refund_ticket` following the Phase 2 JSONL schema.
- **T13 (Authorization boundary):** Customers can never approve refunds or change a ticket's status.

## 4. Acceptance criteria
- **T1-a / X3-a:** Given a SQLite database file, when a refund is issued or a ticket is created and a brand-new store and ticket desk open the same file, then the ticket and refund are still present and refunding the same order item a second time is refused.
- **T2-a:** Given a new ticket created with personal data in the chat summary (phone, email, CNIC, or > 500 chars), when retrieved, then the ticket contains all T2 fields, masks personal data, and caps the chat summary at 500 characters.
- **T3-a:** Given a ticket in `open`, when moved through allowed statuses (`open -> in_progress -> resolved -> closed`), each move succeeds; when an invalid transition is attempted (such as `open -> closed` or `closed -> open`), it fails cleanly with an error.
- **T4-a / T5-a:** Given customer messages with safety words, legal words, or human-request phrases (with mixed case and extra spaces), when handover detection runs, then it returns `"safety"`, `"legal"`, `"asked_for_human"`, or `None` in strict precedence order.
- **T6-a / X4-a:** Given a handover message triaged with a higher or lower priority than the reason default, when the ticket is created, then the higher priority is kept; when triage raises an error, the ticket is still created with the reason default.
- **T7-a:** Given an existing open ticket for `(customer_id, order_id)` or `(customer_id, reason)` without an order, when a second handover arrives for the same key, then no new ticket is created, a note is appended to the existing ticket, and `existing=True` is returned with the same ticket ID.
- **T8-a:** Given eligible refunds of Rs 600 vs Rs 1,500 and an ineligible refund, when requested by the customer assistant, then Rs 600 pays immediately, Rs 1,500 creates a `refund_review` ticket without paying, and the ineligible request is refused with nothing created.
- **T9-a:** Given a chat message that triggers a handover or creates a ticket, when `POST /api/chat` responds, then `ticket` contains `ticket_id` and `status`, and `reply` ends with the ticket ID, status, and `"Our team replies within 24 hours."`.
- **T10-a / T13-a:** Given tickets for two different customers with internal notes populated, when customer A requests their tickets via tool or `GET /api/tickets`, then only customer A's tickets are returned without `internal_note`, and no customer endpoint or tool can change ticket status or approve refunds.
- **T11-a:** Given multiple open tickets with different priorities and creation times plus a refund ticket, when staff commands run (`tickets`, `ticket`, `reply`, `status`, `approve`, `reject`), then open tickets sort urgent-first then oldest-first, replying sets `waiting_on_customer`, approving re-checks refund rules and resolves on success (or refuses without paying if already refunded), and rejecting saves the reason and resolves.
- **T12-a:** Given ticket creation, escalation, staff updates, automatic refund, and refund ticket creation, when reading the JSONL log file, then `ticket_created`, `ticket_updated`, `escalated`, `refund_paid`, and `refund_ticket` events are recorded with required keys and no unmasked PII.

## 5. Edge cases
- **Closed ticket does not block a new ticket for the same order/reason:** Once a previous ticket is `resolved` or `closed`, a new handover creates a fresh ticket ID rather than reopening the closed one.
- **Approving a refund ticket whose item was already refunded:** `approve_refund_ticket` re-runs store eligibility checks, refuses to pay, leaves the ticket open for staff awareness, and returns the exact error message.
- **Approving a non-refund ticket:** Returns `{"ok": False, "error": ...}` cleanly without crashing.

## 6. Not included
- Customer web UI (Feature 7)
- Per-customer 20-message rate limit (`G15`) and 5-try login lockout (`G16`) (Feature 8)
- Staff web dashboard (Bonus)

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Should `Store(data_dir="data", today=None)` keep working in-memory when `db_path` is omitted? | Yes — Phase 1 tests and callers that do not pass `db_path` must keep working identically in memory. |

## 8. Change log
- v1 (2026-12-26): First version covering Feature 6 rules T1 to T13, X3, and X4.
