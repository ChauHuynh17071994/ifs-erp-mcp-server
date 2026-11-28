from ifs_erp_mcp.schema import schema_description


def test_description_mentions_every_tool():
    text = schema_description()
    for tool in (
        "search_customer_orders",
        "get_inventory_level",
        "list_open_purchase_orders",
        "supplier_performance",
    ):
        assert tool in text


def test_description_lists_sites():
    text = schema_description()
    assert all(site in text for site in ("HEL1", "TMP1", "STO1"))
