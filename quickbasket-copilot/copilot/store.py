"""Store data access, order lookup, product search, refunds, and tickets."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii

_ORDER_ID_PATTERN = re.compile(r"^#?qb[\s-]?(\d{4})$", re.IGNORECASE)
_MAX_PRODUCT_RESULTS = 5


def normalize_order_id(text: str) -> str | None:
    """Normalize valid order IDs (for example 'qb1001', '#QB 1001') to 'QB-1001'."""
    if not isinstance(text, str):
        return None
    match = _ORDER_ID_PATTERN.match(text.strip())
    if not match:
        return None
    return f"QB-{match.group(1)}"


def _mask_order_phone(phone: str) -> str:
    """Show only the first 4 and last 2 digits of a customer phone number (R3)."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) >= 6:
        return f"{digits[:4]}-*****{digits[-2:]}"
    return mask_pii(phone)


def _resolve_data_dir(data_dir: str | Path) -> Path:
    """Resolve the store data directory without mutating any files on disk."""
    path = Path(data_dir)
    if path.exists():
        return path
    if data_dir == "data":
        fallback = Path(__file__).resolve().parent.parent / "data"
        if fallback.exists():
            return fallback
    return path


class Store:
    """Isolated in-memory QuickBasket store backed by read-only JSON catalog data."""

    def __init__(self, data_dir: str | Path = "data", today: str | None = None) -> None:
        """Load orders and products from data_dir and initialize empty tickets and refunds."""
        resolved_dir = _resolve_data_dir(data_dir)
        orders_raw = json.loads((resolved_dir / "orders.json").read_text(encoding="utf-8"))
        products_raw = json.loads((resolved_dir / "products.json").read_text(encoding="utf-8"))

        self._today: date = date.fromisoformat(today if today is not None else store_today())
        self._products: list[dict[str, Any]] = [dict(product) for product in products_raw]
        self._products_by_sku: dict[str, dict[str, Any]] = {
            product["sku"].upper(): dict(product) for product in products_raw
        }
        self._orders_by_id: dict[str, dict[str, Any]] = {
            order["order_id"].upper(): dict(order) for order in orders_raw
        }

        self._refunds: list[dict[str, Any]] = []
        self._refunded_keys: set[tuple[str, str]] = set()
        self._tickets: list[dict[str, Any]] = []

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        """Look up an order by ID in any accepted form with masked phone and note."""
        normalized = normalize_order_id(order_id)
        if normalized is None:
            return None

        raw_order = self._orders_by_id.get(normalized)
        if raw_order is None:
            return None

        enriched_items: list[dict[str, Any]] = []
        for item in raw_order["items"]:
            sku = str(item["sku"]).upper()
            product = self._products_by_sku.get(sku, {})
            qty = int(item["qty"])
            price = int(item["price"])
            enriched_items.append(
                {
                    "sku": sku,
                    "name": str(product.get("name", sku)),
                    "category": str(product.get("category", "unknown")),
                    "qty": qty,
                    "price": price,
                    "line_total": qty * price,
                }
            )

        return {
            "order_id": str(raw_order["order_id"]),
            "customer_name": str(raw_order["customer_name"]),
            "phone": _mask_order_phone(str(raw_order["phone"])),
            "area": str(raw_order["area"]),
            "note": mask_pii(str(raw_order.get("note", ""))),
            "status": str(raw_order["status"]),
            "placed_on": raw_order["placed_on"],
            "delivered_on": raw_order["delivered_on"],
            "items": enriched_items,
            "delivery_fee": int(raw_order["delivery_fee"]),
            "total": int(raw_order["total"]),
        }

    def find_products(self, query: str) -> list[dict[str, Any]]:
        """Search products by partial name or SKU (case-insensitive, max 5 results)."""
        if not isinstance(query, str):
            return []
        needle = query.strip().lower()
        if not needle:
            return []

        matches: list[dict[str, Any]] = []
        for product in self._products:
            name = str(product["name"]).lower()
            sku = str(product["sku"]).lower()
            if needle in name or needle in sku:
                matches.append(
                    {
                        "sku": str(product["sku"]),
                        "name": str(product["name"]),
                        "category": str(product["category"]),
                        "price": int(product["price"]),
                        "in_stock": bool(product["in_stock"]),
                    }
                )
                if len(matches) >= _MAX_PRODUCT_RESULTS:
                    break
        return matches
