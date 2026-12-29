"""Cursor paging on the demo connector."""

import pytest
from pydantic import ValidationError

from ifs_erp_mcp import tools
from ifs_erp_mcp.db import ReadOnlyDatabase
from ifs_erp_mcp.paging import decode_cursor, encode_cursor, fingerprint


@pytest.fixture
def db(demo_db):
    database = ReadOnlyDatabase(demo_db)
    yield database
    database.close()


def test_cursor_round_trip():
    filters = {"customer": "Aurora", "status": None}
    assert decode_cursor(encode_cursor(40, filters), filters) == 40
    assert decode_cursor(None, filters) == 0


def test_fingerprint_ignores_key_order():
    assert fingerprint({"a": 1, "b": 2}) == fingerprint({"b": 2, "a": 1})


@pytest.mark.parametrize("bad", ["not-base64!!", "e30", encode_cursor(0, {})])
def test_garbage_cursor_is_rejected(bad):
    with pytest.raises(ValueError, match="invalid cursor"):
        decode_cursor(bad, {})


def test_cursor_bound_to_filters():
    cursor = encode_cursor(10, {"status": "Released"})
    with pytest.raises(ValueError, match="different filters"):
        decode_cursor(cursor, {"status": "Planned"})


def _all_pages(fetch, key, limit):
    seen, cursor, pages = [], None, 0
    while True:
        res = fetch(limit=limit, cursor=cursor)
        seen += res[key]
        pages += 1
        cursor = res["next_cursor"]
        assert res["truncated"] is (cursor is not None)
        if cursor is None:
            return seen, pages


def test_customer_order_pages_cover_the_full_result(db):
    full = tools.search_customer_orders(db, limit=200)
    assert full["next_cursor"] is None
    paged, pages = _all_pages(
        lambda **kw: tools.search_customer_orders(db, **kw), "orders", limit=7
    )
    assert [o["order_no"] for o in paged] == [o["order_no"] for o in full["orders"]]
    assert pages == -(-full["count"] // 7)


def test_open_po_pages_cover_the_full_result(db):
    def fetch(**kw):
        return tools.list_open_purchase_orders(db, as_of="2026-11-15", **kw)

    full = fetch(limit=200)
    paged, _ = _all_pages(fetch, "lines", limit=3)
    key = [(r["order_no"], r["line_no"]) for r in paged]
    assert key == [(r["order_no"], r["line_no"]) for r in full["lines"]]
    assert len(set(key)) == len(key)


def test_cursor_from_other_filters_is_invalid_input(db):
    first = tools.search_customer_orders(db, limit=2)
    with pytest.raises(ValidationError, match="different filters"):
        tools.search_customer_orders(db, status="Released", limit=2, cursor=first["next_cursor"])


def test_page_size_may_change_between_pages(db):
    first = tools.search_customer_orders(db, limit=2)
    second = tools.search_customer_orders(db, limit=5, cursor=first["next_cursor"])
    full = tools.search_customer_orders(db, limit=7)
    assert [o["order_no"] for o in first["orders"] + second["orders"]] == [
        o["order_no"] for o in full["orders"]
    ]
