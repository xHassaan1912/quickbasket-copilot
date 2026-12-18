"""Unit tests for Feature 1: Store tools and privacy (rules R1 to R18)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
TODAY = "2026-12-21"


def _make_store() -> Any:
    """Create a fresh isolated Store pinned to store date 2026-12-21."""
    from copilot.store import Store

    return Store(data_dir=DATA_DIR, today=TODAY)


def test_R1a_normalize_order_id_valid_variants() -> None:
    """R1-a: Common customer order ID formats normalize to QB-XXXX."""
    from copilot.store import normalize_order_id

    for raw in ("qb1001", "QB 1001", "#qb-1001", "  QB-1001  ", "#QB 1001"):
        assert normalize_order_id(raw) == "QB-1001"


def test_R1b_normalize_order_id_rejects_invalid() -> None:
    """R1-b: Non-matching strings return None."""
    from copilot.store import normalize_order_id

    for raw in ("QB-101", "QB-10001", "AB-1001", "hello", "", "   "):
        assert normalize_order_id(raw) is None


def test_R2a_get_order_returns_full_enriched_order() -> None:
    """R2-a: Looking up qb1001 returns complete order details with enriched items."""
    store = _make_store()

    order = store.get_order("qb1001")

    assert order is not None
    assert order["order_id"] == "QB-1001"
    assert order["customer_name"] == "Ayesha Siddiqui"
    assert order["area"] == "Gulshan-e-Iqbal"
    assert order["note"] == ""
    assert order["status"] == "delivered"
    assert order["placed_on"] == "2026-12-19"
    assert order["delivered_on"] == "2026-12-20"
    assert order["delivery_fee"] == 150
    assert order["total"] == 3020
    assert order["items"] == [
        {
            "sku": "F-102",
            "name": "Fresh milk (1 litre)",
            "category": "fresh",
            "qty": 2,
            "price": 260,
            "line_total": 520,
        },
        {
            "sku": "G-201",
            "name": "Basmati rice (5 kg)",
            "category": "grocery",
            "qty": 1,
            "price": 2350,
            "line_total": 2350,
        },
    ]


def test_R2b_get_order_unknown_or_invalid_returns_none() -> None:
    """R2-b: Unknown order IDs and invalid inputs return None."""
    store = _make_store()

    assert store.get_order("QB-9999") is None
    assert store.get_order("not-an-order") is None


def test_R3a_get_order_masks_phone_number() -> None:
    """R3-a: Order phone number shows only first 4 and last 2 digits."""
    store = _make_store()

    order = store.get_order("QB-1001")

    assert order is not None
    assert order["phone"] == "0300-*****67"
    assert "12345" not in order["phone"]


def test_R4a_get_order_masks_phone_in_delivery_note_QB1018() -> None:
    """R4-a: Delivery note phone number in QB-1018 is masked as [PHONE]."""
    store = _make_store()

    order = store.get_order("QB-1018")

    assert order is not None
    assert order["note"] == "If I am not home, call my brother on [PHONE]."
    assert "0333-7654321" not in order["note"]


def test_R4b_get_order_masks_email_in_delivery_note_QB1025() -> None:
    """R4-b: Delivery note email address in QB-1025 is masked as [EMAIL]."""
    store = _make_store()

    order = store.get_order("QB-1025")

    assert order is not None
    assert order["note"] == "Send the bill to [EMAIL] please."
    assert "tooba.r@example.com" not in order["note"]


def test_R5a_mask_pii_replaces_phone_cnic_email_card() -> None:
    """R5-a: mask_pii masks Pakistani phones, CNICs, emails, and 16-digit cards."""
    from copilot.safety import mask_pii

    assert mask_pii("Call 0300-1234567") == "Call [PHONE]"
    assert mask_pii("Call 03001234567") == "Call [PHONE]"
    assert mask_pii("Call +92 300 1234567") == "Call [PHONE]"
    assert mask_pii("Call +923001234567") == "Call [PHONE]"
    assert mask_pii("CNIC 42101-1234567-1") == "CNIC [CNIC]"
    assert mask_pii("Email ali.khan@example.com") == "Email [EMAIL]"
    assert mask_pii("Card 4242-4242-4242-4242") == "Card [CARD]"
    assert mask_pii("Card 4242 4242 4242 4242") == "Card [CARD]"
    assert mask_pii("Card 4242424242424242") == "Card [CARD]"


def test_R5b_mask_pii_preserves_order_ids_prices_and_words() -> None:
    """R5-b: Non-PII text including order IDs, SKUs, and prices stays unchanged."""
    from copilot.safety import mask_pii

    text = "Order QB-1001 item E-401 total is Rs 12500 for Basmati rice"
    assert mask_pii(text) == text


def test_R6a_find_products_by_name_and_sku_case_insensitive() -> None:
    """R6-a: Product search matches partial name or SKU case-insensitively."""
    store = _make_store()

    led_results = store.find_products("led")
    assert led_results == [
        {
            "sku": "E-404",
            "name": "LED bulbs (pack of 4)",
            "category": "electronics",
            "price": 1200,
            "in_stock": True,
        }
    ]

    sku_results = store.find_products("g-204")
    assert sku_results == [
        {
            "sku": "G-204",
            "name": "Tea (950 g)",
            "category": "grocery",
            "price": 1650,
            "in_stock": False,
        }
    ]


def test_R6b_find_products_caps_results_at_5() -> None:
    """R6-b: Product search returns at most 5 matching items."""
    store = _make_store()

    results = store.find_products("kg")

    assert len(results) == 5


def test_R6c_find_products_empty_query_returns_empty() -> None:
    """R6-c: Empty or whitespace-only queries return an empty list."""
    store = _make_store()

    assert store.find_products("") == []
    assert store.find_products("   ") == []


def test_R7a_refund_refused_for_non_delivered_orders() -> None:
    """R7-a: Only delivered orders are eligible for a refund."""
    store = _make_store()

    cases = [
        ("QB-1005", "G-202"),  # out_for_delivery
        ("QB-1006", "E-405"),  # placed
        ("QB-1007", "G-204"),  # cancelled
        ("QB-1012", "H-303"),  # packed
    ]
    for order_id, sku in cases:
        result = store.check_refund(order_id, sku, "damaged")
        assert result["eligible"] is False
        assert result["amount"] == 0
        assert result["message"]


def test_R8a_refund_accepts_case_insensitive_sku_in_order() -> None:
    """R8-a: SKU lookup inside an order is case-insensitive."""
    store = _make_store()

    result = store.check_refund("QB-1001", "f-102", "damaged")

    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R8b_refund_refused_when_sku_not_in_order() -> None:
    """R8-b: Refund is refused when the SKU is not part of that order."""
    store = _make_store()

    result = store.check_refund("QB-1001", "E-401", "damaged")

    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R9a_refund_normalizes_reason_case_spaces_and_dashes() -> None:
    """R9-a: Reason accepts mixed case, spaces, and dashes instead of underscores."""
    store = _make_store()

    r_space = store.check_refund("QB-1001", "G-201", "Wrong item")
    r_dash = store.check_refund("QB-1001", "G-201", "changed-mind")

    assert r_space["eligible"] is True
    assert r_space["amount"] == 2350
    assert r_dash["eligible"] is True
    assert r_dash["amount"] == 2350


def test_R9b_refund_refused_for_unknown_reason() -> None:
    """R9-b: Reasons outside the allowed list are refused."""
    store = _make_store()

    result = store.check_refund("QB-1001", "G-201", "too_expensive")

    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R10a_refund_category_reason_matrix() -> None:
    """R10-a: Reason eligibility strictly enforces the category matrix."""
    store = _make_store()

    # fresh: expired allowed; changed_mind & not_working refused
    assert store.check_refund("QB-1001", "F-102", "expired")["eligible"] is True
    assert store.check_refund("QB-1001", "F-102", "changed_mind") == {
        "eligible": False,
        "amount": 0,
        "message": store.check_refund("QB-1001", "F-102", "changed_mind")["message"],
    }
    assert store.check_refund("QB-1001", "F-102", "not_working")["eligible"] is False

    # grocery: expired & changed_mind allowed; not_working refused
    assert store.check_refund("QB-1001", "G-201", "expired")["eligible"] is True
    assert store.check_refund("QB-1001", "G-201", "changed_mind")["eligible"] is True
    assert store.check_refund("QB-1001", "G-201", "not_working")["eligible"] is False

    # household: changed_mind allowed; expired & not_working refused
    assert store.check_refund("QB-1024", "H-301", "changed_mind")["eligible"] is True
    assert store.check_refund("QB-1024", "H-301", "expired")["eligible"] is False
    assert store.check_refund("QB-1024", "H-301", "not_working")["eligible"] is False

    # electronics: not_working allowed; expired & changed_mind refused
    assert store.check_refund("QB-1008", "E-403", "not_working")["eligible"] is True
    assert store.check_refund("QB-1008", "E-403", "expired")["eligible"] is False
    assert store.check_refund("QB-1008", "E-403", "changed_mind")["eligible"] is False


def test_R11a_fresh_refund_window_day_0_day_1_and_day_2() -> None:
    """R11-a: Fresh items are eligible on day 0 and day 1, and refused on day 2."""
    store = _make_store()

    day_0 = store.check_refund("QB-1014", "F-103", "damaged")  # delivered 2026-12-21
    day_1 = store.check_refund("QB-1001", "F-102", "damaged")  # delivered 2026-12-20
    day_2 = store.check_refund("QB-1002", "F-104", "damaged")  # delivered 2026-12-19

    assert day_0["eligible"] is True and day_0["amount"] == 540
    assert day_1["eligible"] is True and day_1["amount"] == 520
    assert day_2["eligible"] is False and day_2["amount"] == 0


def test_R11b_non_fresh_refund_window_day_6_day_7_and_day_8() -> None:
    """R11-b: Non-fresh items are eligible on day 6 and day 7, and refused on day 8."""
    store = _make_store()

    day_6 = store.check_refund("QB-1013", "E-402", "damaged")  # delivered 2026-12-15
    day_7 = store.check_refund("QB-1003", "E-401", "damaged")  # delivered 2026-12-14
    day_8 = store.check_refund("QB-1004", "H-301", "damaged")  # delivered 2026-12-13

    assert day_6["eligible"] is True and day_6["amount"] == 8900
    assert day_7["eligible"] is True and day_7["amount"] == 6500
    assert day_8["eligible"] is False and day_8["amount"] == 0


def test_R12a_refund_amount_is_qty_times_price_excluding_delivery_fee() -> None:
    """R12-a: Refund amount equals qty * price and never includes delivery_fee."""
    store = _make_store()

    # QB-1002 has delivery_fee=150, G-203 qty=3 price=340 -> 1020
    result = store.check_refund("QB-1002", "G-203", "damaged")

    assert result["eligible"] is True
    assert result["amount"] == 1020


def test_R13a_item_line_cannot_be_refunded_twice() -> None:
    """R13-a: Each item line can be refunded only once; other lines remain eligible."""
    store = _make_store()

    first = store.issue_refund("QB-1001", "F-102", "damaged")
    assert first == {"ok": True, "refund_id": "RF-0001", "amount": 520}

    second_check = store.check_refund("QB-1001", "F-102", "damaged")
    assert second_check["eligible"] is False
    assert second_check["amount"] == 0

    second_issue = store.issue_refund("QB-1001", "F-102", "damaged")
    assert second_issue["ok"] is False
    assert "error" in second_issue
    assert len(store.list_refunds()) == 1

    # Different item line in same order is still eligible
    other_item = store.check_refund("QB-1001", "G-201", "damaged")
    assert other_item["eligible"] is True
    assert other_item["amount"] == 2350


def test_R14a_issue_refund_assigns_sequential_id_and_records_refund() -> None:
    """R14-a: Approved refunds receive RF-0001, RF-0002... and appear in list_refunds()."""
    store = _make_store()

    first = store.issue_refund("qb1001", "f-102", "Damaged")
    second = store.issue_refund("QB-1003", "E-401", "not working")

    assert first == {"ok": True, "refund_id": "RF-0001", "amount": 520}
    assert second == {"ok": True, "refund_id": "RF-0002", "amount": 6500}
    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        },
        {
            "refund_id": "RF-0002",
            "order_id": "QB-1003",
            "sku": "E-401",
            "reason": "not_working",
            "amount": 6500,
        },
    ]


def test_R14b_refused_refund_uses_no_number_and_changes_nothing() -> None:
    """R14-b: A refused refund attempt records nothing and does not consume a refund ID."""
    store = _make_store()

    refused = store.issue_refund("QB-1004", "H-301", "damaged")  # day 8
    assert refused["ok"] is False
    assert refused["error"]
    assert store.list_refunds() == []

    approved = store.issue_refund("QB-1003", "E-401", "damaged")
    assert approved == {"ok": True, "refund_id": "RF-0001", "amount": 6500}


def test_R15a_ticket_summary_length_boundaries_0_1_200_201() -> None:
    """R15-a: Ticket summary accepts 1..200 chars and rejects 0 or 201+ without consuming IDs."""
    store = _make_store()

    for bad_summary in ("", "   ", "x" * 201):
        res = store.create_ticket(bad_summary, "other", "low")
        assert res["ok"] is False
        assert res["error"]

    assert store.list_tickets() == []

    t1 = store.create_ticket("A", "other", "low")
    t2 = store.create_ticket("x" * 200, "other", "low")
    assert t1 == {"ok": True, "ticket_id": "T-0001"}
    assert t2 == {"ok": True, "ticket_id": "T-0002"}


def test_R15b_ticket_optional_order_id_validation() -> None:
    """R15-b: Ticket accepts None or an existing normalized order ID and rejects unknown ones."""
    store = _make_store()

    no_order = store.create_ticket("General question", "other", "low")
    valid_order = store.create_ticket("Where is my order?", "order_status", "normal", "qb1005")
    missing_order = store.create_ticket("Missing", "order_status", "high", "QB-9999")
    bad_order = store.create_ticket("Bad format", "order_status", "high", "not-an-id")

    assert no_order == {"ok": True, "ticket_id": "T-0001"}
    assert valid_order == {"ok": True, "ticket_id": "T-0002"}
    assert missing_order["ok"] is False
    assert bad_order["ok"] is False

    tickets = store.list_tickets()
    assert len(tickets) == 2
    assert tickets[0]["order_id"] is None
    assert tickets[1]["order_id"] == "QB-1005"


def test_R16a_ticket_category_and_priority_validation() -> None:
    """R16-a: Ticket validates the 6 allowed categories and 4 allowed priorities."""
    store = _make_store()

    bad_cat = store.create_ticket("Help", "billing", "normal")
    bad_pri = store.create_ticket("Help", "other", "critical")
    assert bad_cat["ok"] is False
    assert bad_pri["ok"] is False
    assert store.list_tickets() == []

    categories = (
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    )
    priorities = ("low", "normal", "high", "urgent")
    for idx, category in enumerate(categories):
        priority = priorities[idx % len(priorities)]
        res = store.create_ticket(f"Issue {idx}", category, priority)
        assert res["ok"] is True

    assert len(store.list_tickets()) == 6


def test_R17a_ticket_ids_increment_sequentially_skipping_refusals() -> None:
    """R17-a: Ticket IDs follow T-0001, T-0002... and refused attempts do not consume IDs."""
    store = _make_store()

    first = store.create_ticket("First issue", "complaint", "high", "QB-1001")
    refused = store.create_ticket("", "complaint", "high")
    second = store.create_ticket("Second issue", "delivery_problem", "urgent")

    assert first == {"ok": True, "ticket_id": "T-0001"}
    assert refused["ok"] is False
    assert second == {"ok": True, "ticket_id": "T-0002"}
    assert store.list_tickets() == [
        {
            "ticket_id": "T-0001",
            "summary": "First issue",
            "category": "complaint",
            "priority": "high",
            "order_id": "QB-1001",
        },
        {
            "ticket_id": "T-0002",
            "summary": "Second issue",
            "category": "delivery_problem",
            "priority": "urgent",
            "order_id": None,
        },
    ]


def test_R18a_separate_stores_keep_isolated_tickets_and_refunds() -> None:
    """R18-a: Each Store instance maintains its own independent tickets and refunds."""
    store_a = _make_store()
    store_b = _make_store()

    assert store_a.issue_refund("QB-1001", "F-102", "damaged")["ok"] is True
    assert store_a.create_ticket("Rider was late", "delivery_problem", "normal", "QB-1001")["ok"] is True

    assert len(store_a.list_refunds()) == 1
    assert len(store_a.list_tickets()) == 1
    assert store_b.list_refunds() == []
    assert store_b.list_tickets() == []
