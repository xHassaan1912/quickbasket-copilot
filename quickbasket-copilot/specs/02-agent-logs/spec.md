# Spec: Support chat agent and logs

- Feature: 02 Support chat agent and logs
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket's support staff need an AI chat copilot they can run in the terminal to look up real orders and products, check or issue refunds through store rules, create support tickets, and remember conversation context within a chat. At the same time, every interaction must be recorded in a structured, privacy-safe log so the team can audit chats, count outcomes, and inspect errors without ever storing raw personal data or secrets.

## 2. User stories
- As a support agent, I want to chat with the copilot in the terminal and see which tools it runs while working, so that I can answer customer questions accurately using real store data.
- As a support agent, I want the copilot to remember earlier turns in the same chat and let me type `new` to start a fresh chat or `exit` to stop, so that different customers never share context.
- As a support agent, I want the chat to stay alive and offer a ticket if a tool fails, so that a single error never crashes my session.
- As a support lead, I want every chat event written to a structured JSON Lines log with personal data masked and a terminal command to inspect summaries and recent lines, so that I can audit activity safely.

## 3. Rules
- **R24:** The copilot exposes exactly 5 tools: `get_order` (order lookup), `find_products` (product search), `check_refund` (refund eligibility check), `issue_refund` (record a refund), and `create_ticket` (create a support ticket).
- **R25:** The copilot's instructions include the full store policies text and today's store date, and direct it to: use tools for every order fact and never invent facts; check refund eligibility before promising a refund; reply in the customer's language (English, Urdu, or Roman Urdu); talk only about QuickBasket; and create a ticket when it cannot solve a problem.
- **R26:** The copilot remembers earlier messages within the same chat thread, isolates different chat threads completely so they share nothing, and lets staff start a new chat at any time.
- **R27:** Staff interact with the copilot in a terminal chat loop that displays which tools are running while working, prints the final reply only after the run finishes (never streaming unchecked partial reply words), starts a new chat on `new`, and ends cleanly on `exit`.
- **R28:** If a tool raises an error, the error is caught and logged, the copilot apologises and offers to create a ticket, and the chat continues without crashing.
- **R29:** The AI model and API key come only from environment settings, never hardcoded in application code; the agent always uses the model passed into it.
- **L1:** Every logged event is appended as one JSON object per line (JSON Lines) to a single log file, creating parent folders if needed.
- **L2:** Every log line contains `time` (ISO timestamp), `level` (`INFO`, `WARNING`, or `ERROR`), `event`, and `thread_id` whenever inside a chat.
- **L3:** Supported events and levels are: `message_in` (INFO), `message_out` (INFO), `tool_call` (INFO), `approval` (INFO), `guardrail_blocked` (WARNING), `prompt_leak_blocked` (WARNING), `chat_flagged` (WARNING), and `error` (ERROR).
- **L4:** Personal data (phones, CNICs, emails, 16-digit cards) is masked across every text field in every log line, including inside nested dictionaries and lists; the API key is never logged; logged `message_in` and `message_out` text is truncated to at most 500 characters (and `guardrail_blocked` text to at most 200 characters).
- **L5:** Every `tool_call` log line records `tool`, masked `args`, `ok` (true or false), and `ms` (duration in milliseconds).
- **L6:** Every `approval` log line records `tool`, `decision` (`approve`, `reject`, or `auto`), and `reason`.
- **L7:** Log summaries return exact counts for `messages_in`, `messages_out`, `tool_calls`, `tool_errors` (`tool_call` lines with `ok` false), `blocked` (`guardrail_blocked` + `prompt_leak_blocked`), `refunds_approved` (`approval` of `issue_refund` with decision `approve` or `auto`), `refunds_rejected` (`approval` of `issue_refund` with decision `reject`), and `errors` (lines with level `ERROR`). A missing log file returns all zeros.
- **L8:** Staff can view the log summary and the last N log lines (for example `--last 20`) in an easy-to-read format from the terminal.

## 4. Acceptance criteria
- **R24-a:** Given a built copilot agent, when inspecting its registered tools, then the tool names are exactly `["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]` and calling each tool with valid inputs delegates to the matching store operation and returns the result as text.
- **R25-a:** Given a built copilot agent running on a scripted fake model, when a customer sends `"Where is my order qb1005?"`, then the system instructions sent to the model include QuickBasket's store policies (delivery hours, Rs 150 fee, refund rules), today's store date (`2026-12-21`), and the behavior rules (use tools, check refunds first, match customer language, QuickBasket only, escalate with tickets).
- **R26-a:** Given one chat thread (`thread-1`) where the customer first asks `"Where is my order qb1005?"` and then asks `"And what was in it?"`, when the second turn runs, then the model receives the earlier conversation messages from `thread-1`.
- **R26-b:** Given a second chat thread (`thread-2`), when a customer asks `"What was my order number?"`, then the model receives none of the messages from `thread-1`.
- **R27-a:** Given a terminal chat session using a fake model scripted to call `get_order` and then reply, when the user enters a message, then the output shows the tool step while running and prints the final reply after the run completes; entering `new` starts a fresh thread ID, and entering `exit` ends the session cleanly.
- **R28-a:** Given a store whose `get_order` method raises an unexpected error, when the agent executes `get_order`, then the chat does not crash, the tool failure is logged (`tool_call` with `ok: false` and an `error` event), and the copilot returns a polite apology offering a ticket so the session can continue.
- **R29-a:** Given an environment with no API key configured, when building and invoking the copilot agent with a passed-in fake model, then it runs completely offline without ever reading `.env` or creating a real model.
- **L1-a:** Given a log file path inside a not-yet-existing folder, when logging two events, then the folder and file are created automatically and the file contains exactly 2 valid JSON lines.
- **L2-a:** Given a chat message processed under `thread_id = "chat-42"`, when inspecting the resulting log lines, then every line contains an ISO `time`, valid `level`, `event`, and `"thread_id": "chat-42"`.
- **L3-a:** Given a chat turn that invokes `get_order` and replies, when inspecting the log file, then `message_in` (INFO), `tool_call` (INFO), and `message_out` (INFO) events are recorded in order.
- **L4-a (PII masking & nested structures):** Given a log event containing a phone (`0300-1234567`), CNIC (`42101-1234567-1`), email (`user@example.com`), and 16-digit card (`4242-4242-4242-4242`) inside top-level strings, nested dicts, and lists, when logged, then none of the raw personal values appear anywhere in the log file and all are replaced by `[PHONE]`, `[CNIC]`, `[EMAIL]`, and `[CARD]`.
- **L4-b (500-character truncation boundary):** Given a `message_in` event with 499 characters, 500 characters, and 501 characters, when logged, then the 499- and 500-character messages are stored intact while the 501-character message's `text` is truncated to 500 characters while `chars` records `501`.
- **L5-a:** Given a successful tool call (`get_order` with `{"order_id": "qb1005"}`) and a failed tool call, when logged, then each `tool_call` line contains `tool`, masked `args`, `ok` (`true` for success, `false` for failure), and non-negative numeric `ms`.
- **L6-a:** Given an `approval` event for `issue_refund` with decision `"approve"` and another with decision `"reject"` and reason `"Customer withdrew"`, when logged, then both lines contain `tool`, `decision`, and `reason`.
- **L7-a:** Given a log file containing `message_in`, `message_out`, successful and failed `tool_call`s, `guardrail_blocked`, `prompt_leak_blocked`, approved (`approve` and `auto`) and rejected `issue_refund` approvals, and an `ERROR` line, when summarizing the log, then every one of the 8 summary keys matches its exact expected count.
- **L7-b:** Given a path to a missing log file, when summarizing the log, then all 8 summary counters return `0` without raising an error.
- **L8-a:** Given a populated log file, when running the terminal `logs` command and `logs --last 2`, then the summary command prints all summary counts clearly and `--last 2` prints only the last 2 events in readable form.

## 5. Edge cases
- **Empty or non-JSON corrupt lines in log file:** Summarizing or displaying `--last N` ignores blank lines cleanly without crashing.
- **Tool arguments containing personal data:** If a tool such as `create_ticket` receives a phone number or email in its `summary` argument, the logged `tool_call.args` masks it before writing to disk.
- **Invalid or missing order in `get_order` tool:** Looking up `"QB-9999"` is not a crash—the tool returns a clear `"not found"` message with `ok: true`.
- **Multiple `Store` / agent instances:** Two agents created with separate stores and separate log paths never share conversation state, tickets, refunds, or log files.
- **Logs command with missing log file:** Running the terminal `logs` or `logs --last 20` command before any chat has occurred prints zero counts / a clear "no logs yet" message instead of crashing.

## 6. Not included
- Input jailbreak blocking, 1,000-character rejection, and 3-strikes auto-flagging (Feature 3: G1–G4)
- Security system-prompt hardening and secret canary leak check (Feature 3: G5–G6)
- LangChain PII middleware on model input/output (Feature 3: G7)
- Human-in-the-loop pause/approval for `issue_refund` and model/tool call limits (Feature 3: G8–G9)
- Evaluation runner and red-team attack suite (Feature 3: G11–G12)
- Ticket triage command and structured output (Bonus: R19–R23)

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Should the terminal chat stream the model's reply word by word? | No. Show tool steps while working and print the reply only after the run ends so Feature 3 output checks run before anything is displayed. |
| Does `refunds_approved` count both `approve` and `auto` decisions on `issue_refund`? | Yes, `approval` events for `issue_refund` with decision `approve` or `auto` count toward `refunds_approved`, while `reject` counts toward `refunds_rejected`. |

## 8. Change log
- v1 (2026-12-19): first version covering R24 to R29 and L1 to L8
