"""The scenario set must be answerable: running each expected call against the demo
database has to produce output that contains every expected answer fact."""

import json

import pytest

from ifs_erp_mcp.connectors import DemoConnector
from ifs_erp_mcp.guardrails import apply
from ifs_erp_mcp.scenarios import load_scenarios

SCENARIOS = load_scenarios()


@pytest.fixture(scope="module")
def conn(demo_db):
    c = DemoConnector(demo_db)
    yield c
    c.close()


def _as_text(result) -> str:
    text = json.dumps(result)
    # rates are stored as fractions; facts quote them as percentages
    for key in ("on_time_rate",):
        for row in result.get("suppliers", []):
            text += f" {round(row[key] * 100)}"
    return text.lower()


def test_scenario_set_is_well_formed():
    assert len(SCENARIOS.scenarios) >= 12
    tools = {c.tool for s in SCENARIOS.scenarios for c in s.expected_calls}
    assert tools == {
        "search_customer_orders",
        "get_inventory_level",
        "list_open_purchase_orders",
        "supplier_performance",
        "get_customer_order",
        "inventory_shortages",
        "get_purchase_order",
    }


@pytest.mark.parametrize("scenario", SCENARIOS.scenarios, ids=lambda s: s.id)
def test_expected_calls_yield_answer_facts(scenario, conn):
    outputs = []
    for call in scenario.expected_calls:
        args = dict(call.args)
        if call.tool in ("search_customer_orders", "list_open_purchase_orders"):
            args.setdefault("limit", 200)
        while True:  # a paged expected call means walking every page
            result = apply(call.tool, getattr(conn, call.tool)(**args))
            outputs.append(_as_text(result))
            if not result.get("next_cursor"):
                break
            args["cursor"] = result["next_cursor"]
    combined = " ".join(outputs)
    for fact in scenario.answer_facts:
        assert fact.lower() in combined, f"{scenario.id}: {fact!r} not in tool output"
