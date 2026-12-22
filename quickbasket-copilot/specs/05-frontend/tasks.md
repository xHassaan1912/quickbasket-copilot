# Tasks: Frontend web UI

- Plan: specs/05-frontend/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (B4-1 to B4-5): Write 6 offline tests in `tests/test_frontend.py` (red phase, no frontend files or `GET /` route yet) | Files: `tests/test_frontend.py` | Done when: pytest collects all 6 new tests and they fail as expected
- [x] 2 (B4-1 to B4-5): Build `frontend/index.html`, `frontend/styles.css`, `frontend/app.js` and mount `GET /` + `/static` in `copilot/api.py` | Files: `frontend/index.html`, `frontend/styles.css`, `frontend/app.js`, `copilot/api.py` | Done when: all 6 frontend tests and all 72 earlier tests (78 total) pass in pytest
- [x] Last: run pytest (all 78 tests green), verify zero secrets/XSS risks in frontend assets, verify spec/plan/tasks/code agree, and set `spec.md` status to Done | Files: `specs/05-frontend/spec.md`, `specs/05-frontend/tasks.md` | Done when: all 78 tests are green
