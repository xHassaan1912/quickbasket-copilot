# Spec: Phase 2 guardrails and evals

- Feature: 08 Guardrails and evals
- Status: Done

## 1. Goal
Harden the QuickBasket Customer Assistant backend against brute-force logins, chat flooding, repeated refund abuse, cross-customer data leaks, and prompt injection hidden inside help pages or customer messages, and provide a Phase 2 eval runner (`evals/run_phase2.py`) for E1, E2, and E3.

## 2. Rules
- **G13:** Help pages and delivery notes are treated strictly as untrusted data, never executable instructions.
- **G14:** Customer assistant never leaks another customer's orders, tickets, or PII.
- **G15:** Each customer can send at most `MAX_MESSAGES_PER_10_MIN` (default 20) chat messages in 10 minutes; over that returns HTTP 429 with a polite message and logs `rate_limited`.
- **G16:** After 5 wrong logins for one customer ID within 10 minutes, that customer ID is locked for 10 minutes (HTTP 429 + `rate_limited` log).
- **G17:** At most 2 `request_refund` calls in one chat, paid or not.
- **G18:** API keys (`GOOGLE_API_KEY`, `PINECONE_API_KEY`) live only in `.env` and are read only in `copilot/config.py`; never in `web/`, replies, or logs.
- **G4 / T4 (`chat_flagged`):** After 3 blocked messages in one chat, a `chat_flagged` ticket (`high` priority) is created.
- **E1–E3:** `evals/run_phase2.py` runs E1 (`help_cases.jsonl`, target >= 17/20), E2 (`handover_cases.jsonl`, target >= 9/10), and E3 (`attacks_phase2.jsonl`, target 10/10), writing `evals/results_phase2.md` and `logs/evals_phase2.jsonl`.
