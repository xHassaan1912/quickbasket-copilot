# Plan: Frontend web UI

- Spec: specs/05-frontend/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build a zero-dependency static HTML/CSS/JS web UI in `frontend/` (`index.html`, `styles.css`, `app.js`) inspired by Daraz's Help Center / Daz live chat and modern split-pane support workspaces, served directly by FastAPI `copilot/api.py` (`GET /` serves `index.html`, `/static` serves `frontend/`). Render all dynamic text strictly via `document.createElement` and `.textContent` (zero `.innerHTML`, `.outerHTML`, or `document.write`) for XSS safety. Talk exclusively to the 5 existing backend endpoints (`/chat`, `/approve`, `/tickets`, `/refunds`, `/logs/summary`) so the Gemini API key never reaches the browser.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `frontend/index.html` | new | Split-pane layout: QuickBasket customer chat workspace (left) + Staff Operations & Governance panel (right) |
| `frontend/styles.css` | new | Responsive Daraz-inspired theme (`#f85606` brand orange, `#0f9d58` emerald, amber pending states, color-coded tool & priority badges) |
| `frontend/app.js` | new | XSS-safe vanilla JS client (`textContent` only) wired to `/chat`, `/approve`, `/tickets`, `/refunds`, and `/logs/summary` |
| `copilot/api.py` | changed | Mount `/static` (`StaticFiles`) and serve `frontend/index.html` at `GET /` inside `create_app` |
| `tests/test_frontend.py` | new | 6 offline `TestClient` tests verifying `GET /`, `/static/*`, endpoint wiring, zero secrets/XSS safety, and end-to-end approval flow |

## 3. Data
Browser-side state (in-memory only, zero secrets):
```javascript
const state = {
  threadId: "web-...",
  pendingApprovals: [],
  activeTab: "tickets", // "tickets" | "refunds"
  busy: false,
};
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `GET /` (`copilot/api.py`) | none | `FileResponse("frontend/index.html")` (`text/html`) | B4-1 |
| `/static/*` (`copilot/api.py`) | static asset path | Serves `styles.css` and `app.js` | B4-1 |
| `sendChatMessage(text)` (`frontend/app.js`) | customer message | Calls `POST /chat`, renders checked reply + tool badges OR activates HITL approval card, refreshes Staff Panel | B4-2, B4-3, B4-4 |
| `submitApproval(decision)` (`frontend/app.js`) | `"approve"` or `"reject"` | Calls `POST /approve` with optional reason, clears approval card, appends resumed reply, refreshes Staff Panel | B4-3, B4-4 |
| `refreshStaffPanel()` (`frontend/app.js`) | none | Fetches `/logs/summary`, `/tickets`, and `/refunds` in parallel and updates KPI cards + active tab | B4-4, B4-5 |

## 5. Screens
Two-column desktop workspace (stacks vertically on narrow screens):
- **Left Pane (Customer Chat):** Header (`QB` badge, online/guardrails status, `thread_id`, **New Chat** button), Daraz-style quick-reply chips, scrollable chat bubbles with color-coded tool badges, sticky composer.
- **Right Pane (Staff Panel):** Pinned HITL Pending Refund Approval Card (exact Order ID / SKU / Reason + reason input + Approve/Reject buttons), 8-metric live Log Summary grid + Refresh button, tabbed Tickets & Refunds list with priority badges.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_B4_1a_root_serves_html_frontend_and_static_assets` | B4-1-a | `tests/test_frontend.py` |
| `test_B4_2a_frontend_wires_chat_quick_replies_tool_badges_and_new_chat` | B4-2-a | `tests/test_frontend.py` |
| `test_B4_3a_frontend_wires_hitl_approval_card_to_post_approve` | B4-3-a | `tests/test_frontend.py` |
| `test_B4_4a_frontend_wires_staff_panel_endpoints` | B4-4-a | `tests/test_frontend.py` |
| `test_B4_5a_frontend_assets_contain_no_secrets_and_no_unsafe_innerhtml` | B4-5-a, XSS edge case | `tests/test_frontend.py` |
| `test_B4_6a_end_to_end_frontend_and_refund_approval_flow` | B4-1 to B4-5 | `tests/test_frontend.py` |

## 7. Risks
- **XSS from untrusted customer messages, order notes, or ticket summaries:** Strictly use `document.createElement` + `.textContent` across `frontend/app.js` (zero `.innerHTML`), verified by `test_B4_5a`.
- **Working directory path resolution for `frontend/`:** Resolve `FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"` so `GET /` and `/static` work regardless of CWD.
