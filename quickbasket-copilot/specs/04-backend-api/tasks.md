# Tasks: Backend API

- Plan: specs/04-backend-api/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (B3-1 to B3-7): Add `fastapi`, `uvicorn`, and dev `httpx` via `uv`, and write all 8 offline FastAPI `TestClient` tests in `tests/test_api.py` (red phase, no `copilot/api.py` yet) | Files: `pyproject.toml`, `uv.lock`, `tests/test_api.py` | Done when: `uv run pytest` collects all 8 new API tests and they fail because `copilot/api.py` does not exist yet
- [ ] 2 (B3-1 to B3-7): Implement `copilot/api.py` (`create_app`, `get_app`, `POST /chat`, `POST /approve`, `GET /tickets`, `GET /refunds`, `GET /logs/summary`, CORS) | Files: `copilot/api.py` | Done when: all 8 API tests and all 64 earlier tests (72 total) pass in `uv run pytest`
- [ ] Last: run `uv run pytest`, verify FastAPI server startup / endpoints by hand, check spec/plan/tasks/code agree, and set `spec.md` status to Done | Files: `specs/04-backend-api/spec.md`, `specs/04-backend-api/tasks.md` | Done when: all 72 tests are green and manual check passes
