"""Offline tests for Feature 7: Customer web chat (W1-W8)."""

from __future__ import annotations

from pathlib import Path
import re

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def test_W1_login_screen_elements_present() -> None:
    """W1: Login screen asks for customer ID and last 4 phone digits with error area."""
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert 'id="login-form"' in html
    assert 'id="customer-id"' in html
    assert 'id="phone-last4"' in html
    assert 'id="login-error"' in html


def test_W2_W3_W4_chat_screen_typing_sources_and_ticket_ui() -> None:
    """W2, W3, W4: Chat screen has message list, input, send button, typing note, sources, and ticket display."""
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    assert 'id="chat-messages"' in html
    assert 'id="chat-input"' in html
    assert 'id="send-btn"' in html
    assert 'id="typing-indicator"' in html
    assert "typing" in html.lower()

    assert "sources" in js
    assert "ticket" in js
    assert "sendBtn.disabled" in js or "disabled = true" in js


def test_W5_W6_W7_tickets_view_talk_to_person_new_chat_and_logout() -> None:
    """W5, W6, W7: My tickets view, Talk to a person, New chat, and Log out controls exist and call API."""
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    assert "My tickets" in html
    assert "Talk to a person" in html
    assert "New chat" in html
    assert "Log out" in html

    assert "/api/login" in js
    assert "/api/chat" in js
    assert "/api/tickets" in js
    assert "/api/logout" in js


def test_W8_no_secrets_and_mobile_responsive() -> None:
    """W8: web/ contains zero API keys or secrets, calls only backend API, and supports phone screens."""
    assert WEB_DIR.is_dir()
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
    assert "viewport" in html
    assert "@media" in css

    forbidden_patterns = [
        r"GOOGLE_API_KEY",
        r"PINECONE_API_KEY",
        r"QDRANT_API_KEY",
        r"AIza[0-9A-Za-z_-]{20,}",
        r"pcsk_[0-9A-Za-z_-]{10,}",
        r"generativelanguage\.googleapis\.com",
        r"pinecone\.io",
    ]
    for path in WEB_DIR.rglob("*"):
        if path.is_file():
            content = path.read_text(encoding="utf-8", errors="ignore")
            for pattern in forbidden_patterns:
                assert not re.search(pattern, content), f"Forbidden pattern {pattern} found in {path.name}"
