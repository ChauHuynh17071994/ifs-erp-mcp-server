"""Output guardrails applied to every tool result before it reaches the model.

1. **Row limit** - lists are hard-capped at ``MAX_ROWS`` even if a tool forgets to.
2. **Allowed columns** - each tool has an allowlist of row fields; anything else is
   dropped, so a widened SELECT can never leak a column by accident.
3. **PII masking** - e-mail addresses and phone numbers in any string value are masked.
"""

from __future__ import annotations

import re
from typing import Any

from .models import MAX_LIMIT

MAX_ROWS = MAX_LIMIT

ALLOWED_COLUMNS: dict[str, frozenset[str]] = {
    "search_customer_orders": frozenset(
        {
            "order_no", "customer_id", "customer_name", "site", "status", "date_entered",
            "wanted_delivery_date", "order_value", "currency_code",
        }
    ),
    "get_inventory_level": frozenset(
        {
            "part_no", "description", "site", "unit_meas", "qty_onhand", "qty_reserved",
            "qty_available", "safety_stock", "below_safety_stock",
        }
    ),
    "list_open_purchase_orders": frozenset(
        {
            "order_no", "line_no", "supplier_id", "supplier_name", "site", "status", "part_no",
            "buy_qty_due", "planned_receipt_date", "days_overdue", "overdue",
        }
    ),
    "supplier_performance": frozenset(
        {
            "supplier_id", "supplier_name", "contact_email", "received_lines", "on_time_lines",
            "avg_days_late", "on_time_rate",
        }
    ),
    "get_customer_order": frozenset(
        {
            "line_no", "part_no", "description", "buy_qty_due", "sale_unit_price", "line_value",
            "qty_available_at_site", "can_ship",
        }
    ),
    "inventory_shortages": frozenset(
        {
            "part_no", "description", "site", "unit_meas", "qty_available", "safety_stock",
            "shortfall", "qty_on_order", "earliest_planned_receipt", "covered",
            "receipt_overdue",
        }
    ),
    "get_purchase_order": frozenset(
        {
            "line_no", "part_no", "description", "buy_qty_due", "buy_unit_price", "line_value",
            "planned_receipt_date", "arrival_date", "received", "days_late", "overdue",
        }
    ),
}  # fmt: skip

_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
# International numbers (+358 ...) or space-separated local numbers; ISO dates do not match.
_PHONE = re.compile(r"\+\d[\d \-()]{7,}\d|\b\d{2,4} \d{3,4} \d{3,4}\b")


def mask_pii(text: str) -> str:
    text = _EMAIL.sub(lambda m: f"{m.group(1)}***@{m.group(2)}", text)
    return _PHONE.sub(lambda m: "*" * (len(m.group()) - 4) + m.group()[-4:], text)


def _mask(value: Any) -> Any:
    if isinstance(value, str):
        return mask_pii(value)
    if isinstance(value, dict):
        return {k: _mask(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(v) for v in value]
    return value


def apply(tool: str, result: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``result`` with limits, column allowlist and masking applied."""
    allowed = ALLOWED_COLUMNS.get(tool)
    if allowed is None:
        raise KeyError(f"no guardrail policy for tool {tool!r}")
    out: dict[str, Any] = {}
    for key, value in result.items():
        if isinstance(value, list) and value and isinstance(value[0], dict):
            rows = [{k: v for k, v in row.items() if k in allowed} for row in value[:MAX_ROWS]]
            if len(value) > MAX_ROWS:
                out["truncated"] = True
            out[key] = rows
        elif key not in out:
            out[key] = value
    return _mask(out)
