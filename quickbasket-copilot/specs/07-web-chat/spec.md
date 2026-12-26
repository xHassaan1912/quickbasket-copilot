# Spec: Customer web chat

- Feature: 07 Customer web chat
- Status: Done

## 1. Goal
Give QuickBasket customers a fast, mobile-friendly web chat interface in `web/` that logs in with customer ID and last 4 phone digits, chats with the Phase 2 Customer Assistant, displays help-center sources and created tickets, supports one-click human handover, lists the customer's own tickets, and contains zero secrets.

## 2. Rules
- **W1:** Login screen asks for customer ID and last 4 phone digits, showing a clear error on failure.
- **W2:** Chat screen shows conversation history, message input, Send button (disabled while working), and a `"typing…"` indicator.
- **W3:** Sources returned by the backend appear under each assistant answer.
- **W4:** When a ticket is created, the chat shows its ticket number and status.
- **W5:** `"My tickets"` view lists the customer's tickets with status and staff reply.
- **W6:** `"Talk to a person"` button triggers human handover (`asked_for_human`).
- **W7:** `"New chat"` starts a fresh chat (`chat_id`); `"Log out"` clears the session and calls `POST /api/logout`.
- **W8:** No API keys or secrets in `web/`, talks only to our backend `/api/*`, responsive on phone-sized screens.
