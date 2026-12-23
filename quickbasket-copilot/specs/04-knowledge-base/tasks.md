# Tasks: Help center knowledge base (RAG)

- Plan: specs/04-knowledge-base/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (K1 to K8): Write 10 offline failing tests in `tests/test_knowledge.py` using `fake_embeddings()` and `memory_pinecone()` (red phase) | Files: `tests/test_knowledge.py` | Done when: pytest collects all 10 tests and they fail before `copilot/knowledge.py` exists
- [x] 2 (K1 to K8): Implement `load_help_pages`, `split_pages`, `build_index`, and `HelpSearch` in `copilot/knowledge.py` using `langchain-text-splitters` and `langchain-pinecone` | Files: `copilot/knowledge.py` | Done when: all knowledge unit tests pass offline
- [x] 3 (K5): Add `rebuild-index` subcommand in `copilot/cli.py` | Files: `copilot/cli.py` | Done when: `test_K5b_cli_rebuild_index_prints_pages_and_chunks` and all earlier tests pass
- [x] Last: run full offline pytest (Phase 1 + Phase 2), verify spec/plan/tasks/code agree, and set `specs/04-knowledge-base/spec.md` status to Done | Files: `specs/04-knowledge-base/spec.md`, `specs/04-knowledge-base/tasks.md` | Done when: all tests pass offline with zero errors
