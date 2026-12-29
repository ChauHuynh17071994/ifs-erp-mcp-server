"""Agents for the evaluation harness.

:class:`ScriptedAgent` is an offline, keyword-based baseline. It needs no API key, so
the whole harness (scenarios -> tool calls through the real ToolRunner -> scoring) runs
in CI. It is a plumbing check and a floor to compare against, not a measure of LLM
quality: its rules were written while looking at the scenario set.
"""

from __future__ import annotations

import re
from typing import Any, Protocol

from .scoring import ToolCall
from .server import ToolRunner

_PART = re.compile(r"\b([A-Z]{1,4}-\d{1,6})\b")
_ORDER = re.compile(r"\b(CO-\d{1,6})\b")
_PO = re.compile(r"\b(PO-\d{1,6})\b")
_PAGE = re.compile(r"\b(\d{1,3}) at a time\b")
_SITE = re.compile(r"\b(HEL1|TMP1|STO1)\b")
_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_MONTHS = {"october 2026": ("2026-10-01", "2026-10-31")}
_STATUSES = ("Invoiced", "Released", "Planned", "Delivered", "Reserved", "Cancelled")
_NAMES = ("Aurora", "Hydraulix", "Steelworks", "Nordic", "Baltic", "Precision", "Coastal")


class Agent(Protocol):
    name: str

    def run(self, question: str, runner: ToolRunner) -> tuple[list[ToolCall], str]: ...


class ScriptedAgent:
    name = "scripted-baseline"

    def run(self, question: str, runner: ToolRunner) -> tuple[list[ToolCall], str]:
        calls: list[ToolCall] = []

        def call(tool: str, **args: Any) -> dict[str, Any]:
            calls.append(ToolCall(tool, args))
            return runner.run(tool, **args)

        q = question.lower()
        name = next((n for n in _NAMES if n.lower() in q), None)
        date = _DATE.search(question)
        as_of = date.group(1) if date else None

        if po := _PO.search(question):
            args = {"order_no": po.group(1)} | ({"as_of": as_of} if as_of else {})
            res = call("get_purchase_order", **args)
            if not res["found"]:
                return calls, f"Purchase order {po.group(1)} not found."
            parts = []
            for ln in res["lines"]:
                state = f"received {ln['arrival_date']}" if ln["received"] else "not received"
                parts.append(f"line {ln['line_no']} {ln['part_no']}: {state}, "
                             f"{ln['days_late']} days late")  # fmt: skip
            return calls, f"{res['order_no']} ({res['status']}): " + "; ".join(parts) + "."

        if order := _ORDER.search(question):
            res = call("get_customer_order", order_no=order.group(1))
            if not res["found"]:
                return calls, f"Order {order.group(1)} not found."
            blocked = [ln for ln in res["lines"] if not ln["can_ship"]]
            if not blocked:
                return calls, f"Yes, {res['order_no']} can ship complete."
            details = ", ".join(
                f"{ln['part_no']} ({ln['buy_qty_due']:g} ordered, "
                f"{ln['qty_available_at_site']:g} available)"
                for ln in blocked
            )
            return calls, f"No. Lines that cannot ship: {details}."

        if any(w in q for w in ("shortage", "shortfall")) or (
            "below safety stock" in q and not _PART.search(question)
        ):
            site = _SITE.search(question)
            args = {"as_of": as_of} if as_of else {}
            if site:
                args["site"] = site.group(1)
            res = call("inventory_shortages", **args)
            if not res["shortages"]:
                return calls, "No shortages."
            if "late" in q or "overdue" in q:
                late = [r for r in res["shortages"] if r["covered"] and r["receipt_overdue"]]
                found = [
                    f"{r['part_no']} at {r['site']}, planned {r['earliest_planned_receipt']}"
                    for r in late
                ]
                return calls, "; ".join(found) or "None."
            top = res["shortages"][0]
            return calls, (
                f"{res['count']} shortages, {res['uncovered']} not covered by an open PO. "
                f"Largest: {top['part_no']} at {top['site']}, short by {top['shortfall']:g}."
            )

        # "Gearbox GB-12 (part P-104)": prefer the token right after "part", else the first
        parts = _PART.findall(question)
        after_part = re.search(r"\bpart\s+([A-Z]{1,4}-\d{1,6})\b", question)
        if parts:
            part_no = after_part.group(1) if after_part else parts[0]
            site = _SITE.search(question)
            args = {"part_no": part_no} | ({"site": site.group(1)} if site else {})
            res = call("get_inventory_level", **args)
            below = [f"{s['site']} ({s['qty_available']:g})" for s in res["sites"]
                     if s["below_safety_stock"]]  # fmt: skip
            return calls, (
                f"{res['total_available']:g} available."
                + (f" Below safety stock: {', '.join(below)}." if below else "")
            )

        if "purchase order" in q or "po line" in q:
            args = {"as_of": as_of, "limit": 200}
            if "overdue" in q:
                args["overdue_only"] = True
            if name:
                args["supplier"] = name
            res = call("list_open_purchase_orders", **args)
            if not res["lines"]:
                return calls, "0 lines."
            top = max(res["lines"], key=lambda r: r["days_overdue"])
            answer = (
                f"{res['count']} lines. Most overdue: {top['order_no']} "
                f"({top['days_overdue']} days, supplier {top['supplier_id']})."
            )
            if "reliable" in q:
                perf = call("supplier_performance", supplier=top["supplier_id"])
                rate = perf["suppliers"][0]["on_time_rate"] if perf["suppliers"] else 0
                answer += f" On-time rate {round(rate * 100)}%."
            return calls, answer

        if "supplier" in q or "on-time" in q:
            res = call("supplier_performance", **({"supplier": name} if name else {}))
            rows = res["suppliers"]
            pick = rows[-1] if "worst" in q else rows[0]
            return calls, (
                f"{pick['supplier_name']} ({pick['supplier_id']}): "
                f"{round(pick['on_time_rate'] * 100)}% on time."
            )

        if page := _PAGE.search(q):
            size = int(page.group(1))
            orders, cursor = [], None
            while True:
                res = call("search_customer_orders", limit=size,
                           **({"cursor": cursor} if cursor else {}))  # fmt: skip
                orders += res["orders"]
                if not (cursor := res["next_cursor"]):
                    break
            last = orders[-1]["order_no"] if orders else "none"
            return calls, f"{len(orders)} orders over {len(calls)} pages. Last: {last}."

        args: dict[str, Any] = {"limit": 200}
        if status := next((s for s in _STATUSES if s.lower() in q), None):
            args["status"] = status
        if name:
            args["customer"] = name
        for month, (start, end) in _MONTHS.items():
            if month in q:
                args |= {"date_from": start, "date_to": end}
        res = call("search_customer_orders", **args)
        answer = f"{res['count']} orders."
        if res["orders"] and "latest" in q:
            o = res["orders"][0]
            answer += f" Latest: {o['order_no']} worth {o['order_value']} {o['currency_code']}."
        return calls, answer
