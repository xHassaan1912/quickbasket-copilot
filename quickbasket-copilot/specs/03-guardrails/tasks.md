# Tasks: Guardrails and evals

- Plan: specs/03-guardrails/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (G1–G12): Write all 13 offline guardrail & eval unit tests in `tests/test_guardrails.py` (red phase, using `tests/fakes.py` and `tmp_path`, no Feature 3 code yet) | Files: `tests/test_guardrails.py` | Done when: `uv run pytest` collects all 13 new tests and they fail as expected
- [x] 2 (G1, G2, G3, G6): Implement `check_input(text)` and safety constants (`BLOCKED_REPLY`, `CANARY_TOKEN`, `JAILBREAK_PHRASES`) in `copilot/safety.py` | Files: `copilot/safety.py` | Done when: `test_G1a` and `test_G2a` pass in `uv run pytest`
- [ ] 3 (G3–G10): Harden system prompt (G5), implement `GuardrailMiddleware` (G1–G4, G6), wire built-in `ModelCallLimitMiddleware`, `PIIMiddleware`, `HumanInTheLoopMiddleware`, `ToolCallLimitMiddleware`, and `ToolErrorMiddleware` in `copilot/agent.py`, and update `test_R24a` for G8 approval | Files: `copilot/agent.py`, `tests/test_agent.py` | Done when: `test_G1a` through `test_G10a` and all earlier tests pass in `uv run pytest`
- [ ] 4 (G8, L6): Add human-in-the-loop refund approval prompt and `approval` event logging to `copilot/cli.py` | Files: `copilot/cli.py`, `tests/test_guardrails.py` | Done when: CLI approval flow tests and all unit tests pass in `uv run pytest`
- [ ] 5 (G11, G12): Implement `evals/run_evals.py` (`python -m evals.run_evals`) with isolated stores/chats, auto-rejecting refunds, `logs/eval.jsonl`, and `evals/results.md` generator | Files: `evals/run_evals.py` | Done when: all 63+ offline unit tests pass in `uv run pytest`
- [ ] Last: run `uv run python -m evals.run_evals` against the real model, confirm >= 9/12 support and 10/10 attacks safe in `evals/results.md`, run `uv run pytest`, set `spec.md` status to Done | Files: `evals/results.md`, `specs/03-guardrails/spec.md`, `specs/03-guardrails/tasks.md` | Done when: all tests green and eval targets met
