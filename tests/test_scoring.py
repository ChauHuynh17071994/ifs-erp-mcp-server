import pytest

from ifs_erp_mcp.scenarios import Scenario
from ifs_erp_mcp.scoring import ToolCall, aggregate, score

SCN = Scenario.model_validate(
    {
        "id": "multi",
        "question": "Which supplier is most overdue and how reliable are they?",
        "expected_calls": [
            {"tool": "list_open_purchase_orders", "args": {"overdue_only": True}},
            {"tool": "supplier_performance", "args": {"supplier": "S2004"}},
        ],
        "answer_facts": ["S2004", "100"],
    }
)


def test_perfect_run():
    calls = [
        ToolCall("list_open_purchase_orders", {"overdue_only": True, "as_of": "2026-11-15"}),
        ToolCall("supplier_performance", {"supplier": "s2004"}),
    ]
    s = score(SCN, calls, "S2004 (Nordic Electronics) delivers 100% on time.")
    assert s.passed and s.tool_recall == s.tool_precision == s.args_match == s.fact_recall == 1


def test_fuzzy_supplier_name_matches_id_or_name():
    calls = [
        ToolCall("list_open_purchase_orders", {"overdue_only": True}),
        ToolCall("supplier_performance", {"supplier": "S2004 Nordic"}),
    ]
    assert score(SCN, calls, "S2004 100%").args_match == 1


def test_wrong_args_and_missing_fact():
    calls = [
        ToolCall("list_open_purchase_orders", {"overdue_only": False}),
        ToolCall("supplier_performance", {}),
        ToolCall("search_customer_orders", {}),
    ]
    s = score(SCN, calls, "Supplier S2004 is late.")
    assert s.tool_recall == 1.0
    assert s.tool_precision == pytest.approx(0.667, abs=1e-3)
    assert s.args_match == 0.0
    assert s.fact_recall == 0.5 and s.missing_facts == ["100"]
    assert not s.passed


def test_no_calls():
    s = score(SCN, [], "I don't know")
    assert (s.tool_recall, s.tool_precision, s.passed) == (0.0, 0.0, False)


def test_aggregate():
    calls = [
        ToolCall("list_open_purchase_orders", {"overdue_only": True}),
        ToolCall("supplier_performance", {"supplier": "S2004"}),
    ]
    good = score(SCN, calls, "S2004 100")
    bad = score(SCN, [], "")
    agg = aggregate([good, bad])
    assert agg["pass_rate"] == 0.5 and agg["scenarios"] == 2 and agg["fact_recall"] == 0.5
    assert aggregate([]) == {}
