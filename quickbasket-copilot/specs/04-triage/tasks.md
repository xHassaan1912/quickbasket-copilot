# Tasks: Ticket triage (structured output)

- Plan: specs/04-triage/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [ ] 1 (R19–R23, G11): Write all 8 offline triage unit tests in `tests/test_triage.py` (red phase, using `FakeChatModel`, no triage code yet) | Files: `tests/test_triage.py` | Done when: `uv run pytest` collects all 8 new triage tests and they fail as expected
- [ ] 2 (R19–R23): Implement `TicketTriage`, `apply_priority_rules`, and `triage_message` in `copilot/triage.py` | Files: `copilot/triage.py` | Done when: `test_R19a` through `test_R23a` pass in `uv run pytest`
- [ ] 3 (R19, G11): Add `triage` CLI subcommand to `copilot/cli.py` and triage scoring to `evals/run_evals.py` | Files: `copilot/cli.py`, `evals/run_evals.py` | Done when: all 80 offline tests pass in `uv run pytest`
- [ ] Last: run `uv run pytest`, verify Part 8 hand examples (`cli triage`) and triage eval score, set `spec.md` status to Done | Files: `specs/04-triage/spec.md`, `specs/04-triage/tasks.md` | Done when: all tests are green and manual checks match expected outputs
