# Tasks: Store tools and privacy

- Plan: specs/01-store-tools/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (R1–R18): Write all 29 unit tests for Feature 1 acceptance criteria (red phase, no copilot code yet) | Files: `tests/test_store.py` | Done when: `uv run pytest` collects all 29 new tests and they fail because `copilot/safety.py` and `copilot/store.py` do not exist yet
- [x] 2 (R5): Implement `mask_pii(text)` for Pakistani phones, CNICs, emails, and 16-digit card numbers | Files: `copilot/safety.py` | Done when: `test_R5a` and `test_R5b` pass in `uv run pytest`
- [x] 3 (R1–R4, R6, R18): Implement `normalize_order_id`, `Store.__init__`, `get_order`, and `find_products` | Files: `copilot/store.py` | Done when: all `R1`–`R6` tests pass in `uv run pytest`
- [x] 4 (R7–R14, R18): Implement `check_refund`, `issue_refund`, and `list_refunds` with all refund rules in plain Python | Files: `copilot/store.py` | Done when: all `R7`–`R14` tests pass in `uv run pytest`
- [ ] 5 (R15–R18): Implement `create_ticket` and `list_tickets` with validation and per-store isolation | Files: `copilot/store.py` | Done when: all 29 tests in `tests/test_store.py` and all setup tests pass in `uv run pytest`
- [ ] Last: run `uv run pytest`, run Part 7 manual verification calls, verify spec/plan/tasks/code agree, and set `spec.md` status to Done | Files: `specs/01-store-tools/spec.md`, `specs/01-store-tools/tasks.md` | Done when: all tests are green and every manual check matches expected results
