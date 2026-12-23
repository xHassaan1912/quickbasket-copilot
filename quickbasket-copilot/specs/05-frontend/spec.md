# Spec: Frontend web UI

- Feature: Bonus 4 Frontend
- Status: Done
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket staff need a simple, responsive browser interface to chat with the Support Copilot, approve or reject waiting refunds in one click, and monitor live tickets, refunds, and log summary metrics without using the terminal or Swagger docs. All requests must go strictly through the local backend so the Gemini API key never reaches the browser.

## 2. User stories
- As a support agent, I want a browser chat page with message bubbles, tool-activity badges, and a "New Chat" button, so that I can assist customers naturally and reset sessions cleanly.
- As a support supervisor, I want a live Staff Panel beside the chat showing any refund waiting for approval (with Approve and Reject buttons plus a reason box), all created tickets, all paid refunds, and the 8 log summary counters, so that I can oversee money movement and security blocks at a glance.
- As a security lead, I want the frontend to communicate exclusively with the local backend API and never embed or request any API key or secret in browser code.

## 3. Rules
- **B4-1 (Standalone frontend server):** A dedicated zero-dependency frontend server on port `3000` (`http://127.0.0.1:3000`) serves the QuickBasket Support Copilot HTML, CSS, and JS storefront and Staff Panel separately from the FastAPI backend API on port `8000` (which serves API routes only and does not serve HTML at `/`), communicating via CORS.
- **B4-2 (Customer chat UI):** Users can type and send messages, view conversation history with distinct customer and copilot bubbles, see which tools ran for a reply, and click "New Chat" to switch to a fresh thread ID and clear the chat window.
- **B4-3 (Staff approval workflow):** When the backend reports a refund waiting for approval, the Staff Panel highlights the pending refund details (`order_id`, `sku`, `reason`) and provides an optional reason field plus Approve and Reject actions that submit the decision to the backend and display the resumed copilot reply in chat.
- **B4-4 (Live Staff Panel data):** The Staff Panel displays the live 8-counter log summary (`messages_in`, `messages_out`, `tool_calls`, `tool_errors`, `blocked`, `refunds_approved`, `refunds_rejected`, `errors`), the current list of tickets, and the current list of refunds, refreshing automatically after every chat turn or approval decision and on manual refresh.
- **B4-5 (Backend-only & zero secrets in browser):** The frontend only sends requests to the local backend API URL (`http://127.0.0.1:8000`) endpoints (`/chat`, `/approve`, `/tickets`, `/refunds`, `/logs/summary`, `/products`) via CORS. No API key, `.env` value, or external model endpoint ever appears in served HTML, CSS, or JavaScript, and the frontend server blocks `.py` source files (HTTP 404).

## 4. Acceptance criteria
- **B4-1-a:** Given a running frontend server on port `3000` and a separate backend server on port `8000`, when requesting `GET /` on the frontend server, then HTTP 200 is returned with `text/html` content containing the QuickBasket Support Copilot storefront and Staff Panel, while `GET /` on the FastAPI backend returns 404.
- **B4-2-a:** Given the served frontend markup and scripts, when inspecting its behavior, then it wires message submission to `POST /chat` with the active `thread_id`, renders user/copilot messages and tool badges, and supports starting a new chat with a fresh `thread_id`.
- **B4-3-a:** Given `POST /chat` returns `status = "approval_required"`, then the frontend displays the pending refund details with Approve and Reject controls wired to `POST /approve` (sending `thread_id`, `decision`, and `reason`).
- **B4-4-a:** Given the Staff Panel loads or refreshes after a turn/decision, then it fetches `GET /logs/summary`, `GET /tickets`, and `GET /refunds` and renders all 8 counters plus ticket and refund items (with clear empty-state messages when none exist).
- **B4-5-a:** Given the served frontend assets (HTML/CSS/JS), when scanning their content, then requests target `http://127.0.0.1:8000`, no `GOOGLE_API_KEY`, `AIza`, `generativelanguage.googleapis.com`, or secret canary token appears anywhere, and requesting `*.py` server files from the frontend server returns 404.

## 5. Edge cases
- **Submitting empty input from the UI:** Sending an empty or whitespace message either prevents accidental empty clicks or cleanly displays the backend's G3 refusal without breaking the chat UI.
- **XSS / untrusted text in replies, order notes, or ticket summaries:** All customer messages, copilot replies, ticket summaries, and refund details must be rendered as safe text nodes (never injected as raw HTML) so malicious input cannot execute scripts in the browser.
- **Network or HTTP 4xx/5xx error from backend:** If a request fails, the UI shows a clear inline error banner and re-enables the Send / Approve / Reject buttons instead of freezing.

## 6. Not included
- User login / role-based authentication screens
- Real WhatsApp or SMS integration
- Persisting chat history across browser refreshes

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Should the frontend require installing Node/npm or run on FastAPI port 8000? | Keep it zero-dependency static HTML/CSS/JS, but run it on its own dedicated frontend port (`3000`), separate from the FastAPI backend on port `8000` (via CORS). |
| Should the UI look like an online grocery store or a dedicated Customer Care Support portal? | Dedicated Customer Care Support portal (Help Center hero search, self-service support actions, embedded live chat front-and-center, order tracker, interactive FAQ accordion, and separate Staff Panel — no grocery store catalog grid). |

## 8. Change log
- v1 (2026-12-22): first version covering Bonus 4 Frontend chat page and staff panel
- v2 (2026-12-22): Daraz-style Customer Storefront + Help Center + floating live chat widget, separate Staff Panel view switcher, and read-only `GET /products` catalog browse
- v3 (2026-12-22): Decoupled frontend onto standalone port 3000 server (frontend/server.py) calling pure FastAPI backend on port 8000 via CORS
- v4 (2026-12-22): Redesigned UI into a dedicated Customer Care Support Portal (Daraz Help Center + Zendesk/Intercom style) with front-and-center live support chat, FAQ accordion, order tracker, and separate Staff Panel
