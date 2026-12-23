# Tasks: Customer agent and backend

- Plan: specs/05-customer-agent/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [ ] 1 (A1 to A12): Write 11 offline failing tests in `tests/test_customer_agent.py` (red phase) | Files: `tests/test_customer_agent.py` | Done when: pytest collects all 11 tests and they fail before implementation
- [ ] 2 (A1 to A7, A11, A12): Implement `copilot/customer_agent.py` (`load_customers`, `check_login`, `CustomerContext`, `CUSTOMER_TOOL_NAMES`, `build_customer_agent`, `chat_once`) | Files: `copilot/customer_agent.py` | Done when: customer agent tests pass offline
- [ ] 3 (A1, A2, A8 to A12): Update `copilot/api.py` with Phase 2 `create_app` factory, `/api/*` endpoints, strict CORS, and token auth while preserving Phase 1 routes & tests | Files: `copilot/api.py`, `tests/test_frontend.py` | Done when: all 11 new tests and all 104 earlier tests (115 total) pass offline
- [ ] Last: run full offline pytest, verify spec/plan/tasks/code agree, and set `specs/05-customer-agent/spec.md` status to Done | Files: `specs/05-customer-agent/spec.md`, `specs/05-customer-agent/tasks.md` | Done when: all 115 tests pass offline
