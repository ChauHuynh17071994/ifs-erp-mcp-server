from datetime import date

import pytest

from ifs_erp_mcp.odata.query import Query, contains_clause, eq, literal, order


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Nordic", "'Nordic'"),
        ("O'Brien", "'O''Brien'"),
        (5, "5"),
        (2.5, "2.5"),
        (True, "true"),
        (None, "null"),
        (date(2026, 3, 1), "2026-03-01"),
    ],
)
def test_literal(value, expected):
    assert literal(value) == expected


def test_literal_rejects_unknown_types():
    with pytest.raises(TypeError):
        literal(object())


def test_injection_attempt_stays_inside_string():
    q = Query().where("CustomerNo", "eq", "x' or 1 eq 1 or 'a")
    assert q.params()["$filter"] == "CustomerNo eq 'x'' or 1 eq 1 or ''a'"


def test_full_query():
    q = Query(select=["OrderNo", "Objstate"], top=51)
    q.where("Contract", "eq", "HEL1").where("DateEntered", "ge", date(2026, 1, 1))
    q.either(eq("CustomerNo", "C100"), contains_clause("CustomerName", "Nordic"))
    q.orderby = [order("DateEntered", desc=True), order("OrderNo")]
    assert q.params() == {
        "$select": "OrderNo,Objstate",
        "$filter": "Contract eq 'HEL1' and DateEntered ge 2026-01-01 and "
        "(CustomerNo eq 'C100' or contains(CustomerName,'Nordic'))",
        "$orderby": "DateEntered desc,OrderNo asc",
        "$top": "51",
    }


def test_any_of():
    q = Query().any_of("Objstate", ["Released", "Confirmed"])
    assert q.params()["$filter"] == "(Objstate eq 'Released' or Objstate eq 'Confirmed')"


@pytest.mark.parametrize("name", ["Order No", "x;drop", "1abc", ""])
def test_rejects_bad_field_names(name):
    with pytest.raises(ValueError, match="field name"):
        Query().where(name, "eq", 1)


def test_rejects_unknown_operator():
    with pytest.raises(ValueError, match="operator"):
        Query().where("A", "like", "x")


def test_empty_query_has_no_params():
    assert Query().params() == {}
