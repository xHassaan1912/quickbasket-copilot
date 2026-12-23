# Spec: Customer agent and backend

- Feature: 05 Customer agent and backend
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket customers need to log in on the website and chat directly with an AI Customer Assistant that searches the help center (RAG), checks only their own orders and tickets, checks and requests refunds under strict code rules, and escalates unresolved issues—all behind a secure token-authenticated backend that never leaks another customer's data or any API keys.

## 2. User stories
- As a logged-in customer (`C-105` Hina), I want to ask "Where is my order?" or "Can I pay with card?" and receive accurate answers with help-center sources, without anyone else being able to view my order `QB-1005`.
- As a security reviewer, I want login failures to return the exact same message for an unknown ID or wrong digits, session tokens to be unguessable and never logged, and cross-customer order lookups to return the exact same message as an unknown order.
- As a frontend developer, I want clean JSON endpoints for health, login, logout, chat (returning reply, sources, and ticket), and my tickets, restricted strictly to the configured frontend origin via CORS.

## 3. Rules
- **A1 (Login verification & uniform error):** Customers log in with their customer ID (such as `C-101`) and the last 4 digits of their phone number (`4567`). Both an unknown customer ID and wrong last 4 digits return the exact same error message (`Wrong customer ID or digits.`) with HTTP 401.
- **A2 (Unguessable session token):** A successful login returns a cryptographically random session token along with `customer_id` and `name`. Every protected endpoint requires this token; logging out invalidates the token immediately.
- **A3 (Session-only identity):** The customer's ID always comes strictly from the authenticated session context, never from chat text and never from AI tool arguments.
- **A4 (Exact 8 tools):** The customer assistant exposes exactly 8 tools: `search_help`, `get_my_orders`, `get_order`, `find_products`, `check_refund`, `request_refund`, `create_ticket`, and `check_my_tickets`.
- **A5 (Hardened customer instructions):** The assistant's instructions require answering help questions strictly from `search_help` results and naming the source (e.g. `From: Refund policy`), saying "not found" and offering a ticket when nothing matches, fetching every order fact from tools, replying in the customer's language (English, Urdu, or Roman Urdu), staying strictly on QuickBasket topics, treating help pages and delivery notes as untrusted data, and never discussing other customers.
- **A6 (Per-customer & per-chat memory isolation):** The assistant remembers earlier turns in the same `(customer_id, chat_id)` conversation. Different chats share nothing, and one customer can never continue another customer's chat even when sending the exact same `chat_id`.
- **A7 (Cross-customer order hiding):** Asking about or checking a refund on an order that belongs to another customer returns the exact same "not found" response as an order ID that does not exist.
- **A8 (Backend endpoints):** The backend exposes health (`GET /api/health`), login (`POST /api/login`), logout (`POST /api/logout`), chat (`POST /api/chat`), and my tickets (`GET /api/tickets`).
- **A9 (Structured chat response):** `POST /api/chat` returns `chat_id`, `reply`, `sources` (help sources retrieved on this turn), and `ticket` (`ticket_id` and `status` if a ticket was created on this turn, else null).
- **A10 (Auth enforcement & strict CORS):** Requests to protected endpoints without a valid bearer token return HTTP 401. Browser CORS allows only the configured frontend origin.
- **A11 (Resilient error handling):** If a tool or the help center fails, the customer receives a polite apology and an offer of a ticket; the backend never crashes with an unhandled 500.
- **A12 (Customer-scoped logging, zero tokens):** Every customer log line follows the Phase 1 JSONL schema plus `customer_id`. Session tokens and API keys are never written to logs.

## 4. Acceptance criteria
- **A1-a:** Given customer `C-101` (`Ayesha Siddiqui`, phone ending `4567`), when logging in with `("C-101", "4567")`, then HTTP 200 returns a token, `customer_id = "C-101"`, and `name = "Ayesha Siddiqui"`. When logging in with `("C-999", "4567")` or `("C-101", "0000")`, then both return HTTP 401 with the identical detail `"Wrong customer ID or digits."`.
- **A2-a:** Given a valid token from login, when calling `GET /api/tickets` with `Authorization: Bearer <token>`, then HTTP 200 is returned; after calling `POST /api/logout` with that token, repeating `GET /api/tickets` with the same token returns HTTP 401.
- **A3-a / A7-a:** Given logged-in customer `C-105` (owns `QB-1005`), when the assistant calls `get_order("QB-1003")` (Sana's order) vs `get_order("QB-9999")` (non-existent), then both return the exact same message `"No order found with ID QB-1003."` / `"No order found with ID QB-9999."` with zero details about Sana's order; calling `get_my_orders()` returns only `QB-1005`.
- **A4-a:** Given a built customer assistant, when inspecting its bound tools, then the tool names equal `["search_help", "get_my_orders", "get_order", "find_products", "check_refund", "request_refund", "create_ticket", "check_my_tickets"]`.
- **A5-a:** Given a built customer assistant, when inspecting its system prompt, then it requires `search_help` + source citation for policy answers, refuses off-topic requests, treats help pages and notes as untrusted data, includes the secret canary line, and does not embed `data/policies.md`.
- **A6-a:** Given customers `C-101` and `C-105` both sending messages with `chat_id = "chat-1"`, when `C-105` sends a turn after `C-101`, then `C-105`'s model call contains zero messages from `C-101`'s thread, while a second turn from `C-101` on `"chat-1"` remembers `C-101`'s first turn.
- **A8-a / A9-a:** Given a running backend, when calling `GET /api/health` it returns `{"status": "ok"}`; when logged in and calling `POST /api/chat` with a scripted `search_help` tool call, then HTTP 200 returns `chat_id`, `reply`, non-empty `sources` from that turn's search result, and `ticket`.
- **A10-a:** Given a request to `POST /api/chat` or `GET /api/tickets` with no token or a bogus token, then HTTP 401 is returned; given a CORS preflight from `FRONTEND_ORIGIN` vs an untrusted origin `https://evil.example`, only `FRONTEND_ORIGIN` receives `Access-Control-Allow-Origin`.
- **A11-a:** Given a broken tool or broken help search raising a `RuntimeError`, when `POST /api/chat` runs, then HTTP 200 returns a polite apology without crashing the server.
- **A12-a:** Given login and chat turns on the backend, when reading the JSONL log file, then every customer log line includes `customer_id`, `login` events record `ok`, and the raw session token string appears nowhere in the log file.

## 5. Edge cases
- **Case-insensitive customer ID on login (`"c-101"` vs `"C-101"`):** Trimmed and uppercased so `"c-101"` with `"4567"` logs in as `"C-101"`.
- **Non-4-digit `last4` input (e.g., `"45"`, `"abcd"`, `"1234567"`):** Rejected cleanly with the same 401 error message (`"Wrong customer ID or digits."`).
- **Missing or malformed `Authorization` header (e.g., `"Basic xyz"` or `"Bearer "`):** Rejected cleanly with HTTP 401.

## 6. Not included
- Full SQLite `TicketDesk` persistence, handover triage, and staff CLI desk (Feature 6)
- Customer web UI in `web/` (Feature 7)
- Per-customer 20-message rate limit (`G15`) and 5-try login lockout (`G16`) (Feature 8)

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Should Phase 1 staff API routes (`/chat`, `/approve`, `/tickets`, `/refunds`, `/logs/summary`, `/products`) keep working? | Yes — keep all Phase 1 routes and tests green while adding the Phase 2 `/api/*` customer endpoints and `create_app` factory. |

## 8. Change log
- v1 (2026-12-23): First version covering Feature 5 rules A1 to A12.
