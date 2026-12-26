# Tasks: Phase 2 guardrails and evals

- Plan: specs/08-guardrails-evals/plan.md

- [x] 1 (G13 to G18, G4): Write 10 offline guardrail tests in `tests/test_guardrails_phase2.py` (red phase)
- [x] 2 (G15, G16, G4): Enforce G15 chat rate limit, G16 login lockout, and `chat_flagged` ticket in `copilot/api.py`
- [x] 3 (E1 to E3): Implement `evals/run_phase2.py`
- [x] Last: Run full offline `uv run pytest`, mark spec Done, commit on `feature/08-guardrails-evals`
