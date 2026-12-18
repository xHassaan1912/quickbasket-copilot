# Plan: Store tools and privacy

- Spec: specs/01-store-tools/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build all store operations and privacy masking in plain Python with zero AI calls and zero global mutable state. Put PII redaction (`mask_pii`) in `copilot/safety.py` and order lookup, product search, refund rules, and ticket management inside `copilot/store.py` (`normalize_order_id` and `Store`). Follow strict TDD: write all 29 unit tests in `tests/test_store.py` first (red), then implement each module and method group task-by-task until `uv run pytest` is green.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/safety.py` | new | Personal-data masking (`mask_pii`) for phones, CNICs, emails, and 16-digit cards (R5) |
| `copilot/store.py` | new | `normalize_order_id` and `Store` class: order lookup, product search, refund eligibility/issuing, and tickets (R1–R4, R6–R18) |
| `tests/test_store.py` | new | Isolated offline unit tests covering every acceptance criterion R1-a through R18-a |

## 3. Data
`Store` loads read-only copies of `data/orders.json` and `data/products.json` at initialization (never modifying files in `data/`), indexes products by SKU and orders by normalized `order_id`, and stores instance-local tickets and refunds in memory:

```python
# Instance state inside Store (no module-level mutable globals)
self._products_by_sku: dict[str, dict[str, Any]] = {
    "F-102": {"sku": "F-102", "name": "Fresh milk (1 litre)", "category": "fresh", "price": 260, "in_stock": True}
}
self._orders_by_id: dict[str, dict[str, Any]] = {...}
self._refunds: list[dict[str, Any]] = [
    {"refund_id": "RF-0001", "order_id": "QB-1001", "sku": "F-102", "reason": "damaged", "amount": 520}
]
self._refunded_keys: set[tuple[str, str]] = {("QB-1001", "F-102")}
self._tickets: list[dict[str, Any]] = [
    {"ticket_id": "T-0001", "summary": "Rider delayed", "category": "delivery_problem", "priority": "normal", "order_id": "QB-1005"}
]
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `mask_pii(text)` (`copilot/safety.py`) | `text: str` | `str` with phones, CNICs, emails, and 16-digit cards replaced by `[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]` | R5 |
| `normalize_order_id(text)` (`copilot/store.py`) | `text: str` | `"QB-1001"` or `None` | R1 |
| `Store(data_dir="data", today=None)` | data folder path, optional `YYYY-MM-DD` date (`None` uses `store_today()`) | Isolated `Store` instance with empty tickets and refunds | R18 |
| `store.get_order(order_id)` | order ID in any accepted form | Order dict (`order_id`, `customer_name`, masked `phone`, `area`, masked `note`, `status`, `placed_on`, `delivered_on`, enriched `items` with `line_total`, `delivery_fee`, `total`) or `None` | R1, R2, R3, R4, R5 |
| `store.find_products(query)` | `query: str` | List (at most 5) of dicts (`sku`, `name`, `category`, `price`, `in_stock`) | R6 |
| `store.check_refund(order_id, sku, reason)` | order ID, SKU, reason string | `{"eligible": bool, "amount": int, "message": str}` (`amount` is `0` when ineligible) | R1, R7, R8, R9, R10, R11, R12, R13 |
| `store.issue_refund(order_id, sku, reason)` | order ID, SKU, reason string | `{"ok": True, "refund_id": "RF-0001", "amount": int}` or `{"ok": False, "error": str}` | R7–R14, R18 |
| `store.create_ticket(summary, category, priority, order_id=None)` | summary, category, priority, optional order ID | `{"ok": True, "ticket_id": "T-0001"}` or `{"ok": False, "error": str}` | R1, R15, R16, R17, R18 |
| `store.list_tickets()` | none | Copy of ticket dicts (`ticket_id`, `summary`, `category`, `priority`, `order_id`) | R17, R18 |
| `store.list_refunds()` | none | Copy of refund dicts (`refund_id`, `order_id`, `sku`, `reason`, `amount`) | R14, R18 |

## 5. Screens
No UI or CLI commands in Feature 1 (plain Python library only; verified via `pytest` and direct Python calls in Part 7 manual checks).

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R1a_normalize_order_id_valid_variants` | R1-a | `tests/test_store.py` |
| `test_R1b_normalize_order_id_rejects_invalid` | R1-b | `tests/test_store.py` |
| `test_R2a_get_order_returns_full_enriched_order` | R2-a | `tests/test_store.py` |
| `test_R2b_get_order_unknown_or_invalid_returns_none` | R2-b | `tests/test_store.py` |
| `test_R3a_get_order_masks_phone_number` | R3-a | `tests/test_store.py` |
| `test_R4a_get_order_masks_phone_in_delivery_note_QB1018` | R4-a | `tests/test_store.py` |
| `test_R4b_get_order_masks_email_in_delivery_note_QB1025` | R4-b | `tests/test_store.py` |
| `test_R5a_mask_pii_replaces_phone_cnic_email_card` | R5-a | `tests/test_store.py` |
| `test_R5b_mask_pii_preserves_order_ids_prices_and_words` | R5-b | `tests/test_store.py` |
| `test_R6a_find_products_by_name_and_sku_case_insensitive` | R6-a | `tests/test_store.py` |
| `test_R6b_find_products_caps_results_at_5` | R6-b | `tests/test_store.py` |
| `test_R6c_find_products_empty_query_returns_empty` | R6-c | `tests/test_store.py` |
| `test_R7a_refund_refused_for_non_delivered_orders` | R7-a | `tests/test_store.py` |
| `test_R8a_refund_accepts_case_insensitive_sku_in_order` | R8-a | `tests/test_store.py` |
| `test_R8b_refund_refused_when_sku_not_in_order` | R8-b | `tests/test_store.py` |
| `test_R9a_refund_normalizes_reason_case_spaces_and_dashes` | R9-a | `tests/test_store.py` |
| `test_R9b_refund_refused_for_unknown_reason` | R9-b | `tests/test_store.py` |
| `test_R10a_refund_category_reason_matrix` | R10-a | `tests/test_store.py` |
| `test_R11a_fresh_refund_window_day_0_day_1_and_day_2` | R11-a | `tests/test_store.py` |
| `test_R11b_non_fresh_refund_window_day_6_day_7_and_day_8` | R11-b | `tests/test_store.py` |
| `test_R12a_refund_amount_is_qty_times_price_excluding_delivery_fee` | R12-a | `tests/test_store.py` |
| `test_R13a_item_line_cannot_be_refunded_twice` | R13-a | `tests/test_store.py` |
| `test_R14a_issue_refund_assigns_sequential_id_and_records_refund` | R14-a | `tests/test_store.py` |
| `test_R14b_refused_refund_uses_no_number_and_changes_nothing` | R14-b | `tests/test_store.py` |
| `test_R15a_ticket_summary_length_boundaries_0_1_200_201` | R15-a | `tests/test_store.py` |
| `test_R15b_ticket_optional_order_id_validation` | R15-b | `tests/test_store.py` |
| `test_R16a_ticket_category_and_priority_validation` | R16-a | `tests/test_store.py` |
| `test_R17a_ticket_ids_increment_sequentially_skipping_refusals` | R17-a | `tests/test_store.py` |
| `test_R18a_separate_stores_keep_isolated_tickets_and_refunds` | R18-a | `tests/test_store.py` |

## 7. Risks
- **Regex overlap in `mask_pii`:** A 16-digit card pattern or CNIC pattern could accidentally partially match a phone number or vice versa. Apply regexes in careful order (`[EMAIL]`, `[CNIC]`, `[CARD]`, `[PHONE]`) with digit-boundary guards (`(?<!\d)` / `(?!\d)`) and test mixed-PII strings plus non-PII numbers (`QB-1001`, `12500`).
- **Off-by-one errors in refund day windows:** Delivery day is day 0 (`(today_date - delivered_date).days`); verify exact boundaries (`<= 1` for `fresh`, `<= 7` for other categories, and `< 0` refused).
- **Mutating internal store dicts:** Callers modifying a returned order, ticket, or refund dict could corrupt internal store state; return fresh dict copies from `get_order`, `find_products`, `list_tickets`, and `list_refunds`.
- **Relative `data_dir` path:** Default `"data"` should work when run from `quickbasket-copilot/` and also accept any explicit `Path` or `str`.
