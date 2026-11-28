import pytest

from ifs_erp_mcp import guardrails
from ifs_erp_mcp.db import ReadOnlyDatabase
from ifs_erp_mcp.tools import supplier_performance


@pytest.mark.parametrize(
    ("raw", "masked"),
    [
        ("orders@steelworks.fi.example", "o***@steelworks.fi.example"),
        ("call +358 40 1234567 now", "call ***********4567 now"),
        ("no pii here", "no pii here"),
        ("CO-00012", "CO-00012"),
        ("2026-11-15", "2026-11-15"),
        ("040 123 4567", "********4567"),
    ],
)
def test_mask_pii(raw, masked):
    assert guardrails.mask_pii(raw) == masked


def test_disallowed_columns_are_dropped():
    result = {"orders": [{"order_no": "CO-1", "contact_phone": "+358401234567"}], "count": 1}
    assert guardrails.apply("search_customer_orders", result) == {
        "orders": [{"order_no": "CO-1"}],
        "count": 1,
    }


def test_rows_are_hard_capped():
    rows = [{"order_no": f"CO-{i}"} for i in range(guardrails.MAX_ROWS + 5)]
    out = guardrails.apply("search_customer_orders", {"orders": rows, "truncated": False})
    assert len(out["orders"]) == guardrails.MAX_ROWS and out["truncated"] is True


def test_nested_strings_are_masked():
    out = guardrails.apply("supplier_performance", {"note": ["mail a.b@x.example"]})
    assert out == {"note": ["mail a***@x.example"]}


def test_unknown_tool_has_no_policy():
    with pytest.raises(KeyError):
        guardrails.apply("drop_tables", {})


def test_supplier_contact_is_masked_end_to_end(demo_db):
    with ReadOnlyDatabase(demo_db) as db:
        out = guardrails.apply("supplier_performance", supplier_performance(db))
    emails = [s["contact_email"] for s in out["suppliers"]]
    assert emails and all("***@" in e for e in emails)
