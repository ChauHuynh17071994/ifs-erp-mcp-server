import pytest
from pydantic import ValidationError

from ifs_erp_mcp.models import (
    InventoryLevelInput,
    OpenPurchaseOrdersInput,
    SearchCustomerOrdersInput,
    SupplierPerformanceInput,
)


def test_valid_search_input():
    m = SearchCustomerOrdersInput(customer=" Acme ", status="Released", date_from="2026-01-01")
    assert m.customer == "Acme" and m.limit == 50


@pytest.mark.parametrize(
    "kwargs",
    [
        {"status": "Shipped"},
        {"date_from": "01/02/2026"},
        {"date_from": "2026-02-01", "date_to": "2026-01-01"},
        {"limit": 0},
        {"limit": 10_000},
        {"customer": ""},
        {"customer": "x" * 200},
        {"unexpected": 1},
    ],
)
def test_invalid_search_input(kwargs):
    with pytest.raises(ValidationError):
        SearchCustomerOrdersInput(**kwargs)


def test_part_no_is_normalised():
    assert InventoryLevelInput(part_no="p-101", site="hel1").model_dump() == {
        "part_no": "P-101",
        "site": "HEL1",
    }


@pytest.mark.parametrize("part_no", ["P101", "'; DROP TABLE x --", "P-"])
def test_bad_part_no(part_no):
    with pytest.raises(ValidationError):
        InventoryLevelInput(part_no=part_no)


def test_as_of_must_be_a_date():
    with pytest.raises(ValidationError):
        OpenPurchaseOrdersInput(as_of="yesterday")


def test_supplier_date_range_checked():
    with pytest.raises(ValidationError):
        SupplierPerformanceInput(date_from="2026-12-01", date_to="2026-11-01")


def test_tools_reject_invalid_input(demo_db):
    from ifs_erp_mcp.db import ReadOnlyDatabase
    from ifs_erp_mcp.tools import search_customer_orders

    with ReadOnlyDatabase(demo_db) as db, pytest.raises(ValidationError):
        search_customer_orders(db, status="Bogus")
