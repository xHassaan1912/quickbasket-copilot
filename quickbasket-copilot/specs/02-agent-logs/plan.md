# Plan: Support chat agent and logs

- Spec: specs/02-agent-logs/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build structured JSON Lines logging in `copilot/logs.py` with recursive PII masking (`mask_pii` from `copilot/safety.py`) and 8-counter summaries. Build the LangChain 1.x support agent in `copilot/agent.py` using `create_agent`, the 5 store tools, a system prompt loaded from `data/policies.md` plus today's date, `InMemorySaver` for per-thread memory, a custom `AgentMiddleware` for logging (`message_in`, `tool_call`, `error`, `message_out`), and `ToolErrorMiddleware` so broken tools never crash the chat. Add the `chat` and `logs` terminal commands in `copilot/cli.py`. Follow TDD: write `tests/test_logs.py` and `tests/test_agent.py` first using `tests/fakes.py` and pytest `tmp_path` (zero real model calls).

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/logs.py` | new | `log_event`, `summarize_logs`, recursive PII masking, text truncation, and `read_last_logs` helper (L1–L8) |
| `copilot/agent.py` | new | `TOOL_NAMES`, `build_system_prompt`, `LoggingMiddleware`, and `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` using LangChain 1.x `create_agent` + `ToolErrorMiddleware` (R24–R29, L1–L5) |
| `copilot/cli.py` | new | CLI entrypoint (`python -m copilot.cli chat`, `logs`, `logs --last N`) with step updates during run and final reply only at end (R26, R27, L8) |
| `tests/test_logs.py` | new | Offline unit tests for L1–L8 using pytest `tmp_path` |
| `tests/test_agent.py` | new | Offline unit tests for R24–R29 and agent-side logging using `tests/fakes.py` and `tmp_path` |

## 3. Data
Log lines in `logs/copilot.jsonl` (one JSON object per line, matching `TECH-REQUIREMENTS.md` section 6):

```json
{"time": "2026-12-21T14:05:09", "level": "INFO", "event": "message_in", "thread_id": "chat-42", "text": "My phone is [PHONE]", "chars": 24}
{"time": "2026-12-21T14:05:09", "level": "INFO", "event": "tool_call", "thread_id": "chat-42", "tool": "get_order", "args": {"order_id": "qb1005"}, "ok": true, "ms": 1.2}
{"time": "2026-12-21T14:05:10", "level": "INFO", "event": "message_out", "thread_id": "chat-42", "text": "Your order QB-1005 is out for delivery."}
```

Summary dict returned by `summarize_logs(path)`:
```python
{
    "messages_in": 1,
    "messages_out": 1,
    "tool_calls": 1,
    "tool_errors": 0,
    "blocked": 0,
    "refunds_approved": 0,
    "refunds_rejected": 0,
    "errors": 0,
}
```

### Middleware order in `build_agent` (Feature 2)
1. `LoggingMiddleware(log_path)` (`before_agent` logs `message_in`; `after_agent` logs `message_out`; `wrap_tool_call` logs `tool_call` with duration/status and logs `error` on exception)
2. `ToolErrorMiddleware(on_error=...)` (placed around tool execution so any tool exception is converted into a clean error `ToolMessage` instead of crashing the run)

*(In Feature 3, guardrail, PII, approval, and call-limit middleware will be layered into this pipeline in documented order.)*

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `log_event(path, event, level="INFO", **fields)` (`copilot/logs.py`) | file path, event name, level, extra fields | Writes one masked JSON line (creating parent dirs) and returns the written dict | L1, L2, L3, L4, L5, L6 |
| `summarize_logs(path)` (`copilot/logs.py`) | file path | Dict with exact 8 keys (`messages_in`, `messages_out`, `tool_calls`, `tool_errors`, `blocked`, `refunds_approved`, `refunds_rejected`, `errors`); missing file returns all zeros | L7 |
| `TOOL_NAMES` (`copilot/agent.py`) | constant list | `["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]` | R24 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` (`copilot/agent.py`) | chat model, `Store`, optional checkpointer (defaults to `InMemorySaver()`), log path | Compiled LangChain 1.x agent from `create_agent` with 5 tools, policies system prompt, `LoggingMiddleware`, and `ToolErrorMiddleware` | R24, R25, R26, R28, R29, L1–L5 |
| `run_chat_turn(agent, thread_id, user_text, on_tool=None)` (`copilot/cli.py`) | agent, thread ID, message, optional tool-step callback | Streams `updates`, notifies tool names while running, returns final reply text after run finishes | R27 |
| `main(argv=None)` (`copilot/cli.py`) | CLI args (`chat`, `logs`, `logs --last N`) | Interactive staff chat (`new`/`exit`) or formatted log summary / last N entries | R26, R27, L8 |

## 5. Screens
Terminal CLI (`uv run python -m copilot.cli`):
- `chat`: shows a welcome banner and current chat prompt (`You: `), prints `... using <tool_name>` as tools run, prints `Copilot: <reply>` only after the full turn completes; `new` starts a new `thread_id`; `exit` quits cleanly.
- `logs`: prints the 8 summary counts in a clean aligned table.
- `logs --last N`: prints the last N log entries in one readable line per event (`time | LEVEL | event | thread_id | details`).

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_L1a_log_event_creates_parent_dir_and_writes_jsonl` | L1-a | `tests/test_logs.py` |
| `test_L2a_log_line_includes_time_level_event_and_thread_id` | L2-a | `tests/test_logs.py` |
| `test_L4a_log_event_masks_pii_recursively_in_dicts_and_lists` | L4-a | `tests/test_logs.py` |
| `test_L4b_log_event_truncates_message_text_at_500_chars` | L4-b | `tests/test_logs.py` |
| `test_L6a_log_event_records_approval_decision_and_reason` | L6-a | `tests/test_logs.py` |
| `test_L7a_summarize_logs_counts_all_8_metrics_accurately` | L7-a | `tests/test_logs.py` |
| `test_L7b_summarize_logs_missing_file_returns_all_zeros` | L7-b | `tests/test_logs.py` |
| `test_L8a_cli_logs_prints_summary_and_last_n_lines` | L8-a | `tests/test_logs.py` |
| `test_R24a_agent_exposes_exact_5_tools_and_delegates_to_store` | R24-a | `tests/test_agent.py` |
| `test_R25a_system_prompt_includes_policies_date_and_behavior_rules` | R25-a | `tests/test_agent.py` |
| `test_R26a_same_thread_remembers_earlier_messages` | R26-a | `tests/test_agent.py` |
| `test_R26b_different_threads_share_nothing` | R26-b | `tests/test_agent.py` |
| `test_R27a_cli_chat_shows_tool_steps_prints_final_reply_and_handles_new_exit` | R27-a | `tests/test_agent.py` |
| `test_R28a_broken_tool_logs_error_and_does_not_crash_chat` | R28-a | `tests/test_agent.py` |
| `test_R29a_build_agent_runs_offline_with_passed_in_fake_model` | R29-a | `tests/test_agent.py` |
| `test_L3a_L5a_agent_logs_message_in_tool_call_with_timing_and_message_out` | L3-a, L5-a | `tests/test_agent.py` |

## 7. Risks
- **Accessing `thread_id` inside custom middleware:** Read `thread_id` from LangGraph's runnable config (`langgraph.config.get_config().get("configurable", {}).get("thread_id")`) with a safe fallback when invoked without a thread config, so every chat log line reliably includes `thread_id`.
- **Tool error logging + non-crashing recovery:** Ensure `LoggingMiddleware.wrap_tool_call` catches exceptions, logs `tool_call` (`ok=False`, `ms`) and `error` (`level="ERROR"`), and re-raises into `ToolErrorMiddleware` (or handles it cleanly) so both logs AND recovery work every time.
- **Unmasked PII in tool args or error strings:** Recursively apply `mask_pii` to every string inside `**fields` (dicts, lists, tuples) in `log_event`, and also strip any configured `GOOGLE_API_KEY` value if it ever appeared in an error string.
- **Windows terminal Unicode (Urdu):** Ensure CLI output uses safe UTF-8 handling and clean ASCII/UTF-8 formatting.
