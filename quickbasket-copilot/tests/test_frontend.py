"""Offline FastAPI TestClient & standalone server tests for Bonus 4: Frontend web UI."""

from __future__ import annotations

import importlib.util
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from copilot.store import Store
from tests.fakes import FakeChatModel, tool_call_reply

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FRONTEND_SERVER_PATH = Path(__file__).resolve().parent.parent / "frontend" / "server.py"
TODAY = "2026-12-21"


def _make_client(
    model: FakeChatModel,
    tmp_path: Path,
) -> tuple[TestClient, Store, Path]:
    """Create an isolated FastAPI TestClient backed by a FakeChatModel and tmp_path logs."""
    from copilot.api import create_app

    store = Store(data_dir=DATA_DIR, today=TODAY)
    log_path = tmp_path / "frontend_copilot.jsonl"
    app = create_app(
        model=model,
        store=store,
        log_path=log_path,
        frontend_origin="http://127.0.0.1:3000",
    )
    return TestClient(app), store, log_path


def _load_create_frontend_server() -> Any:
    """Load create_frontend_server from frontend/server.py without turning frontend/ into a package."""
    spec = importlib.util.spec_from_file_location("frontend_server", FRONTEND_SERVER_PATH)
    assert spec is not None and spec.loader is not None, f"Missing {FRONTEND_SERVER_PATH}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.create_frontend_server


@contextmanager
def _running_frontend_server() -> Iterator[str]:
    """Start the standalone frontend server on an ephemeral local port for isolated tests."""
    create_frontend_server = _load_create_frontend_server()
    server = create_frontend_server(host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_B4_1a_standalone_frontend_server_serves_html_css_js_and_blocks_py(
    tmp_path: Path,
) -> None:
    """B4-1-a: Standalone frontend server serves HTML/CSS/JS, blocks .py, and backend GET / returns 404."""
    client, _store, _log_path = _make_client(FakeChatModel(replies=[]), tmp_path)
    assert client.get("/").status_code == 404

    with _running_frontend_server() as base_url:
        root_res = httpx.get(f"{base_url}/")
        assert root_res.status_code == 200
        assert "text/html" in root_res.headers.get("content-type", "")
        assert "QuickBasket Support Copilot" in root_res.text
        assert "Staff Panel" in root_res.text
        assert "./styles.css" in root_res.text
        assert "./app.js" in root_res.text

        css_res = httpx.get(f"{base_url}/styles.css")
        assert css_res.status_code == 200
        assert "text/css" in css_res.headers.get("content-type", "")

        js_res = httpx.get(f"{base_url}/app.js")
        assert js_res.status_code == 200
        assert "javascript" in js_res.headers.get("content-type", "").lower()

        py_res = httpx.get(f"{base_url}/server.py")
        assert py_res.status_code == 404


def test_B4_2a_frontend_wires_chat_quick_replies_tool_badges_and_new_chat() -> None:
    """B4-2-a: Frontend HTML/JS wires chat form, quick-reply chips, tool badges, and API_BASE."""
    with _running_frontend_server() as base_url:
        html = httpx.get(f"{base_url}/").text
        for required_id in ("new-chat-btn", "chat-form", "chat-input", "chat-messages"):
            assert required_id in html
        assert "data-quick-msg" in html

        js = httpx.get(f"{base_url}/app.js").text
        assert "API_BASE" in js
        assert "http://127.0.0.1:8000" in js
        assert "/chat" in js
        assert "tools_called" in js
        assert "threadId" in js


def test_B4_3a_frontend_wires_hitl_approval_card_to_post_approve() -> None:
    """B4-3-a: Frontend HTML/JS renders pending approval card and posts decisions to /approve."""
    with _running_frontend_server() as base_url:
        html = httpx.get(f"{base_url}/").text
        for required_id in ("approval-card", "approve-btn", "reject-btn", "approval-reason"):
            assert required_id in html

        js = httpx.get(f"{base_url}/app.js").text
        assert "approval_required" in js
        assert "/approve" in js
        assert "thread_id" in js
        assert "decision" in js
        assert "reason" in js


def test_B4_4a_frontend_wires_staff_panel_endpoints() -> None:
    """B4-4-a: Staff Panel includes all 8 log metrics, tickets/refunds tabs, and endpoint fetches."""
    with _running_frontend_server() as base_url:
        html = httpx.get(f"{base_url}/").text
        for metric in (
            "messages_in",
            "messages_out",
            "tool_calls",
            "tool_errors",
            "blocked",
            "refunds_approved",
            "refunds_rejected",
            "errors",
        ):
            assert metric in html
        for control_id in ("refresh-btn", "tab-tickets", "tab-refunds"):
            assert control_id in html

        js = httpx.get(f"{base_url}/app.js").text
        assert "/logs/summary" in js
        assert "/tickets" in js
        assert "/refunds" in js


def test_B4_5a_frontend_assets_contain_no_secrets_and_no_unsafe_innerhtml() -> None:
    """B4-5-a: Served frontend assets expose zero secrets/keys and avoid unsafe innerHTML."""
    with _running_frontend_server() as base_url:
        root_res = httpx.get(f"{base_url}/")
        css_res = httpx.get(f"{base_url}/styles.css")
        js_res = httpx.get(f"{base_url}/app.js")
        assert root_res.status_code == 200
        assert css_res.status_code == 200
        assert js_res.status_code == 200

        html = root_res.text
        css = css_res.text
        js = js_res.text
        combined = "\n".join((html, css, js))

        for forbidden in (
            "GOOGLE_API_KEY",
            "AIza",
            "generativelanguage.googleapis.com",
            "QB-SECRET-7731",
        ):
            assert forbidden not in combined

        for unsafe_sink in ("innerHTML", "outerHTML", "document.write"):
            assert unsafe_sink not in js


def test_B4_6a_end_to_end_cors_and_refund_approval_flow(tmp_path: Path) -> None:
    """B4-6-a: CORS preflight passes for port 3000 and /chat pause + /approve updates refunds/summary."""
    model = FakeChatModel(
        replies=[
            tool_call_reply(
                "issue_refund",
                {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
            ),
            "Refund RF-0001 processed.",
        ]
    )
    client, _store, _log_path = _make_client(model, tmp_path)

    preflight = client.options(
        "/chat",
        headers={
            "Origin": "http://127.0.0.1:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") in (
        "*",
        "http://127.0.0.1:3000",
    )

    chat_res = client.post(
        "/chat",
        headers={"Origin": "http://127.0.0.1:3000"},
        json={
            "thread_id": "ui-e2e-1",
            "message": "The milk in order QB-1001 was spoiled, I want a refund",
        },
    )
    assert chat_res.status_code == 200
    assert chat_res.json()["status"] == "approval_required"
    assert client.get("/refunds").json() == []

    approve_res = client.post(
        "/approve",
        headers={"Origin": "http://127.0.0.1:3000"},
        json={
            "thread_id": "ui-e2e-1",
            "decision": "approve",
            "reason": "Verified photo",
        },
    )
    assert approve_res.status_code == 200
    assert approve_res.json()["status"] == "ok"
    assert "RF-0001" in approve_res.json()["reply"]

    refunds = client.get("/refunds").json()
    assert len(refunds) == 1
    assert refunds[0]["refund_id"] == "RF-0001"
    assert refunds[0]["amount"] == 520

    summary = client.get("/logs/summary").json()
    assert summary["refunds_approved"] == 1


def test_B4_7a_products_endpoint_lists_and_filters_catalog(tmp_path: Path) -> None:
    """B4-7-a: GET /products returns catalog items, supports filtering, and allows CORS origin."""
    model = FakeChatModel(replies=[])
    client, _store, _log_path = _make_client(model, tmp_path)

    all_res = client.get("/products", headers={"Origin": "http://127.0.0.1:3000"})
    assert all_res.status_code == 200
    assert all_res.headers.get("access-control-allow-origin") in (
        "*",
        "http://127.0.0.1:3000",
    )
    all_items = all_res.json()
    assert len(all_items) == 20
    assert {"sku", "name", "category", "price", "in_stock"} <= set(all_items[0].keys())

    elec_res = client.get("/products?category=electronics")
    assert elec_res.status_code == 200
    elec_items = elec_res.json()
    assert len(elec_items) == 5
    assert all(item["category"] == "electronics" for item in elec_items)

    rice_res = client.get("/products?q=rice")
    assert rice_res.status_code == 200
    rice_items = rice_res.json()
    assert any(item["sku"] == "G-201" for item in rice_items)


def test_B4_8a_customer_care_portal_live_chat_faqs_and_staff_switcher() -> None:
    """B4-8-a: UI presents a dedicated Customer Care Support Portal with live chat, FAQs, and Staff switcher."""
    with _running_frontend_server() as base_url:
        html = httpx.get(f"{base_url}/").text
        for required_id in (
            "view-customer-btn",
            "view-staff-btn",
            "customer-view",
            "staff-view",
            "help-search-form",
            "help-search",
            "chat-panel",
            "track-order-form",
            "faq-accordion",
            "backend-status",
            "staff-pending-badge",
        ):
            assert required_id in html

        for grocery_storefront_text in (
            "Shop QuickBasket Catalog",
            "Fresh Groceries &amp; Home Essentials",
            "Fresh Groceries & Home Essentials",
        ):
            assert grocery_storefront_text not in html

        js = httpx.get(f"{base_url}/app.js").text
        assert "API_BASE" in js
        assert "customer-view" in js
        assert "staff-view" in js
        assert "help-search-form" in js
        assert "backend-status" in js
        for unsafe_sink in ("innerHTML", "outerHTML", "document.write"):
            assert unsafe_sink not in js
