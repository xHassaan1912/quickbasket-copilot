# Tasks: Tickets, handover and staff desk

- Plan: specs/06-tickets/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [ ] 1 (T1 to T13, X3, X4): Write 13 offline failing tests in `tests/test_tickets.py` (red phase) | Files: `tests/test_tickets.py` | Done when: pytest collects all 13 tests and they fail before implementation
- [ ] 2 (T1 to T7, T10, T11, X3): Add SQLite `db_path` persistence to `copilot/store.py` and implement `copilot/tickets.py` (`REASONS`, `STATUSES`, `MOVES`, `detect_handover`, `TicketDesk`, `approve_refund_ticket`, `reject_refund_ticket`) | Files: `copilot/store.py`, `copilot/tickets.py` | Done when: all `Store` and `TicketDesk` unit tests pass offline
- [ ] 3 (T4 to T10, T12, T13, X4): Wire `TicketDesk`, `detect_handover`, automatic triage with fallback, T9 24-hour confirmation, and Phase 2 ticket/escalation log events into `copilot/customer_agent.py` and `copilot/api.py` | Files: `copilot/customer_agent.py`, `copilot/api.py` | Done when: all API and agent handover tests pass offline
- [ ] 4 (T11, T12): Add `staff` terminal desk subcommands (`tickets`, `ticket`, `reply`, `status`, `approve`, `reject`) to `copilot/cli.py` | Files: `copilot/cli.py` | Done when: all CLI staff tests and full `uv run pytest` pass offline
- [ ] Last: run full offline pytest, verify spec/plan/tasks/code agree, and set `specs/06-tickets/spec.md` status to Done | Files: `specs/06-tickets/spec.md`, `specs/06-tickets/tasks.md` | Done when: all tests pass offline
