# Tasks: Support chat agent and logs

- Plan: specs/02-agent-logs/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (R24–R29, L1–L8): Write all 16 offline unit tests for Feature 2 in `tests/test_logs.py` and `tests/test_agent.py` (red phase, using `tests/fakes.py` and `tmp_path`, no copilot code yet) | Files: `tests/test_logs.py`, `tests/test_agent.py` | Done when: `uv run pytest` collects all 16 new tests and they fail because `copilot/logs.py`, `copilot/agent.py`, and `copilot/cli.py` do not exist yet
- [x] 2 (L1–L7): Implement `log_event`, `summarize_logs`, recursive PII masking, and text truncation in `copilot/logs.py` | Files: `copilot/logs.py` | Done when: `test_L1a` through `test_L7b` in `tests/test_logs.py` pass in `uv run pytest`
- [x] 3 (R24–R26, R28, R29, L1–L5): Implement `TOOL_NAMES`, policies system prompt, 5 store tools, `LoggingMiddleware`, `ToolErrorMiddleware`, and `build_agent` in `copilot/agent.py` | Files: `copilot/agent.py` | Done when: all non-CLI tests in `tests/test_agent.py` pass in `uv run pytest`
- [ ] 4 (R26, R27, L8): Implement `chat` (`new`, `exit`, step updates, final reply after run) and `logs` (`--last N`) CLI commands in `copilot/cli.py` | Files: `copilot/cli.py` | Done when: all 16 Feature 2 tests and all earlier tests (50 total) pass in `uv run pytest`
- [ ] Last: run `uv run pytest`, verify Part 7 manual checks (interactive chat + `logs` + `logs --last 20` + PII check), verify spec/plan/tasks/code agree, and set `spec.md` status to Done | Files: `specs/02-agent-logs/spec.md`, `specs/02-agent-logs/tasks.md` | Done when: all tests are green and manual checks pass
