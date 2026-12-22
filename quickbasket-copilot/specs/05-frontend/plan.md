# Plan: Frontend web UI

- Spec: specs/05-frontend/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build a zero-dependency static HTML/CSS/JS web UI in `frontend/` (`index.html`, `styles.css`, `app.js`) inspired by Daraz's Help Center / Daraz live chat and modern split-pane support workspaces, served by its own standalone Python HTTP server (`frontend/server.py`) on port `3000` (`http://127.0.0.1:3000`). Keep `copilot/api.py` strictly as a pure FastAPI backend API on port `8000` (`http://127.0.0.1:8000`) with CORS enabled and zero HTML/static routes. Render all dynamic text strictly via `document.createElement` and `.textContent` (zero `.innerHTML`, `.outerHTML`, or `document.write`) for XSS safety, and point all browser `fetch` calls to `API_BASE` (`http://127.0.0.1:8000`) so the Gemini API key never reaches the browser.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `frontend/index.html` | changed | Customer Storefront + Help Center + floating chat widget + Staff Panel referencing `./styles.css` and `./app.js` |
| `frontend/styles.css` | existing | Responsive Daraz-inspired theme (`#f85606` brand orange, `#0f9d58` emerald, amber pending states, color-coded tool & priority badges) |
| `frontend/app.js` | changed | XSS-safe vanilla JS client (`textContent` only) calling `API_BASE` (`http://127.0.0.1:8000`) over CORS |
| `frontend/server.py` | new | Standalone stdlib `ThreadingHTTPServer` serving `frontend/` on port `3000` while blocking `.py` and `__pycache__` paths (404) |
| `copilot/api.py` | changed | Pure FastAPI backend API with `CORSMiddleware` and `GET /products` (removed `/` and `/static` HTML serving) |
| `tests/test_frontend.py` | changed | 8 offline tests verifying standalone port-3000 server, `.py` 404 blocking, backend `/` 404 separation, CORS preflight, zero secrets/XSS safety, and approval flow |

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
| `create_frontend_server(host, port)` (`frontend/server.py`) | `host="127.0.0.1"`, `port=3000` | `ThreadingHTTPServer` serving HTML/CSS/JS and returning 404 for `*.py` | B4-1, B4-5 |
| `sendChatMessage(text)` (`frontend/app.js`) | customer message | Calls `POST {API_BASE}/chat`, renders checked reply + tool badges OR activates HITL approval card, refreshes Staff Panel | B4-2, B4-3, B4-4 |
| `submitApproval(decision)` (`frontend/app.js`) | `"approve"` or `"reject"` | Calls `POST {API_BASE}/approve` with optional reason, clears approval card, appends resumed reply, refreshes Staff Panel | B4-3, B4-4 |
| `refreshStaffPanel()` (`frontend/app.js`) | none | Fetches `{API_BASE}/logs/summary`, `{API_BASE}/tickets`, and `{API_BASE}/refunds` in parallel and updates KPI cards + active tab | B4-4, B4-5 |

## 5. Screens
Two-view Customer Care workspace with a clean top switcher (`Customer Care` vs `Staff Panel`) and live backend connection pill (`backend-status`):
- **Customer Care Support Portal (default):** Help Center gradient hero with prominent support search (`help-search-form`) and quick popular chips, 6 self-service topic cards (`Track My Order`, `Returns & Refunds`, `Cancel an Order`, `Damaged / Missing Item`, `Product Availability`, `Delivery & Policies`), and a 2-column Care Hub featuring an always-visible embedded Live Customer Care Chat (`chat-panel`) on the left and a Customer Self-Service Sidebar (Quick Order Tracker `track-order-form`, 4-item FAQ accordion `faq-accordion`, and Support SLA card) on the right.
- **Staff Panel View (separate tab):** Pinned HITL Pending Refund Approval Card (exact Order ID / SKU / Reason + reason input + Approve/Reject buttons), 8-metric live Log Summary grid + Refresh button, tabbed Tickets & Refunds list with priority badges.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_B4_1a_standalone_frontend_server_serves_html_css_js_and_blocks_py` | B4-1-a, B4-5-a | `tests/test_frontend.py` |
| `test_B4_2a_frontend_wires_chat_quick_replies_tool_badges_and_new_chat` | B4-2-a | `tests/test_frontend.py` |
| `test_B4_3a_frontend_wires_hitl_approval_card_to_post_approve` | B4-3-a | `tests/test_frontend.py` |
| `test_B4_4a_frontend_wires_staff_panel_endpoints` | B4-4-a | `tests/test_frontend.py` |
| `test_B4_5a_frontend_assets_contain_no_secrets_and_no_unsafe_innerhtml` | B4-5-a, XSS edge case | `tests/test_frontend.py` |
| `test_B4_6a_end_to_end_cors_and_refund_approval_flow` | B4-1 to B4-5 | `tests/test_frontend.py` |
| `test_B4_7a_products_endpoint_lists_and_filters_catalog` | v2 catalog browse | `tests/test_frontend.py` |
| `test_B4_8a_customer_care_portal_live_chat_faqs_and_staff_switcher` | Customer Care Portal & switcher | `tests/test_frontend.py` |

## 7. Risks
- **XSS from untrusted customer messages, order notes, or ticket summaries:** Strictly use `document.createElement` + `.textContent` across `frontend/app.js` (zero `.innerHTML`), verified by `test_B4_5a`.
- **Working directory path resolution for `frontend/`:** Resolve `FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"` so `GET /` and `/static` work regardless of CWD.
