# Tasks: Frontend web UI

- Plan: specs/05-frontend/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (B4-1 to B4-5): Write 6 offline tests in `tests/test_frontend.py` (red phase, no frontend files or `GET /` route yet) | Files: `tests/test_frontend.py` | Done when: pytest collects all 6 new tests and they fail as expected
- [x] 2 (B4-1 to B4-5): Build `frontend/index.html`, `frontend/styles.css`, `frontend/app.js` and mount `GET /` + `/static` in `copilot/api.py` | Files: `frontend/index.html`, `frontend/styles.css`, `frontend/app.js`, `copilot/api.py` | Done when: all 6 frontend tests and all 72 earlier tests (78 total) pass in pytest
- [x] Last: run pytest (all 78 tests green), verify zero secrets/XSS risks in frontend assets, verify spec/plan/tasks/code agree, and set `spec.md` status to Done | Files: `specs/05-frontend/spec.md`, `specs/05-frontend/tasks.md` | Done when: all 78 tests are green
- [x] 3 (B4-1 to B4-5): Update `tests/test_frontend.py` for standalone port-3000 server, `.py` blocking, backend `/` 404 separation, and CORS preflight (red phase) | Files: `tests/test_frontend.py` | Done when: pytest collects all 8 updated frontend tests and they fail as expected
- [x] 4 (B4-1 to B4-5): Create `frontend/server.py`, decouple `copilot/api.py`, and update `frontend/index.html` + `frontend/app.js` with `API_BASE` (`http://127.0.0.1:8000`) | Files: `frontend/server.py`, `copilot/api.py`, `frontend/index.html`, `frontend/app.js` | Done when: all 80 tests in pytest pass and `spec.md` is set to Done
- [x] 5 (B4-8): Update `test_B4_8a` in `tests/test_frontend.py` for the dedicated Customer Care Support Portal layout and verify red phase | Files: `tests/test_frontend.py` | Done when: `test_B4_8a` collects cleanly and fails before UI edits
- [x] 6 (B4-8): Redesign `frontend/index.html`, `frontend/styles.css`, `frontend/app.js` as a dedicated Customer Care Support Portal and add `flush=True` in `frontend/server.py` | Files: `frontend/index.html`, `frontend/styles.css`, `frontend/app.js`, `frontend/server.py` | Done when: all 80 pytest tests pass and `spec.md` is set to Done
