# Plan: Phase 2 guardrails and evals

- Spec: specs/08-guardrails-evals/spec.md

## 1. Approach
Add in-memory sliding-window counters per customer ID inside `create_app` (`copilot/api.py`) for G15 (chat message rate limit, 20 / 10 min) and G16 (5 failed logins / 10 min -> 10 min lockout), plus `chat_flagged` ticket creation after 3 blocked messages in one chat (G4/T4). Add 10 offline guardrail tests in `tests/test_guardrails_phase2.py` covering G13–G18 and `chat_flagged`. Implement `evals/run_phase2.py` for E1, E2, and E3.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/api.py` | changed | Enforce G15 chat rate limit, G16 login lockout, `rate_limited` log event, and `chat_flagged` ticket after 3 blocked messages |
| `evals/run_phase2.py` | new | Phase 2 eval runner for E1, E2, E3 writing `evals/results_phase2.md` and `logs/evals_phase2.jsonl` |
| `tests/test_guardrails_phase2.py` | new | 10 offline tests covering G13–G18 and `chat_flagged` |
