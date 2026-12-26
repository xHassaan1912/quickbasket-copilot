# Plan: Customer web chat

- Spec: specs/07-web-chat/spec.md

## 1. Approach
Build a clean, dependency-free static web app in `web/` (`index.html`, `styles.css`, `app.js`) that talks exclusively to `POST /api/login`, `POST /api/logout`, `POST /api/chat`, and `GET /api/tickets` using Bearer token auth stored only in memory/sessionStorage. Keep responsive CSS for phone screens (`<= 640px`).

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `web/index.html` | new | Login view, Chat view, My Tickets view, Talk to a person, New chat, Log out |
| `web/styles.css` | new | Clean QuickBasket theme + mobile-responsive layout (W8) |
| `web/app.js` | new | API client for `/api/login`, `/api/chat`, `/api/tickets`, `/api/logout` with typing state, sources, and ticket badges |
| `tests/test_web_chat.py` | new | Offline tests verifying W1–W8 markup, JS handlers, zero secrets, and backend flow |
