"""Drive the server through a real MCP client session (in-memory transport)."""

import json

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from ifs_erp_mcp.server import build_server

EXPECTED_TOOLS = {
    "search_customer_orders",
    "get_inventory_level",
    "list_open_purchase_orders",
    "supplier_performance",
    "get_customer_order",
    "inventory_shortages",
    "get_purchase_order",
}


@pytest.fixture
def server(demo_db, tmp_path):
    return build_server(demo_db, tmp_path / "audit.jsonl")


def _payload(result):
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(result.content[0].text)


async def test_lists_read_only_tools(server):
    async with create_connected_server_and_client_session(server) as client:
        listed = (await client.list_tools()).tools
    assert {t.name for t in listed} == EXPECTED_TOOLS
    for tool in listed:
        assert tool.annotations.readOnlyHint is True
        assert tool.description


async def test_call_tool_round_trip(server):
    async with create_connected_server_and_client_session(server) as client:
        result = await client.call_tool("get_inventory_level", {"part_no": "p-104", "site": "HEL1"})
    assert not result.isError
    data = _payload(result)
    assert data["part_no"] == "P-104" and data["sites"][0]["qty_available"] == 7


async def test_invalid_input_is_a_tool_error(server):
    async with create_connected_server_and_client_session(server) as client:
        result = await client.call_tool("search_customer_orders", {"status": "Shipped"})
    assert result.isError
    assert "Invalid input" in result.content[0].text


async def test_pii_is_masked_over_the_wire(server):
    async with create_connected_server_and_client_session(server) as client:
        result = await client.call_tool("supplier_performance", {})
    emails = [s["contact_email"] for s in _payload(result)["suppliers"]]
    assert all("***@" in e for e in emails)


async def test_schema_resource(server):
    async with create_connected_server_and_client_session(server) as client:
        uris = {str(r.uri) for r in (await client.list_resources()).resources}
        text = (await client.read_resource("ifs://schema")).contents[0].text
    assert {"ifs://schema", "ifs://schema/ddl"} <= uris
    assert "supplier_performance" in text


async def test_calls_are_audited(server, tmp_path):
    async with create_connected_server_and_client_session(server) as client:
        await client.call_tool("list_open_purchase_orders", {"overdue_only": True})
    lines = (tmp_path / "audit.jsonl").read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["tool"] == "list_open_purchase_orders"


async def test_build_server_reuses_an_existing_runner(demo_db, tmp_path):
    from ifs_erp_mcp.audit import AuditLog
    from ifs_erp_mcp.connectors import DemoConnector
    from ifs_erp_mcp.server import ToolRunner

    audit = tmp_path / "shared.jsonl"
    runner = ToolRunner(DemoConnector(demo_db), AuditLog(audit))
    async with create_connected_server_and_client_session(build_server(runner=runner)) as client:
        await client.call_tool("get_inventory_level", {"part_no": "P-104"})
    runner.run("supplier_performance")
    assert len(audit.read_text().splitlines()) == 2


async def test_get_customer_order_over_mcp(server):
    async with create_connected_server_and_client_session(server) as client:
        result = await client.call_tool("get_customer_order", {"order_no": "CO-00003"})
    data = _payload(result)
    assert data["order_no"] == "CO-00003" and data["can_ship_complete"] is False


async def test_inventory_shortages_over_mcp(server):
    async with create_connected_server_and_client_session(server) as client:
        result = await client.call_tool("inventory_shortages", {"as_of": "2026-11-15"})
    data = _payload(result)
    assert data["count"] == 9 and data["uncovered"] == 8


async def test_lists_prompts(server):
    async with create_connected_server_and_client_session(server) as client:
        prompts = {p.name: p for p in (await client.list_prompts()).prompts}
    assert set(prompts) == {"overdue_po_review", "shortage_check", "order_fulfilment"}
    assert [a.name for a in prompts["order_fulfilment"].arguments] == ["order_no"]
    assert prompts["order_fulfilment"].arguments[0].required is True
    assert prompts["shortage_check"].arguments[0].required is False


async def test_prompt_names_only_registered_tools(server):
    async with create_connected_server_and_client_session(server) as client:
        tool_names = {t.name for t in (await client.list_tools()).tools}
        got = await client.get_prompt("overdue_po_review", {"as_of": "2026-11-15"})
    text = got.messages[0].content.text
    assert "as of 2026-11-15" in text
    named = {name for name in tool_names if name in text}
    assert named == {"list_open_purchase_orders", "supplier_performance", "inventory_shortages"}


async def test_order_prompt_includes_the_order_number(server):
    async with create_connected_server_and_client_session(server) as client:
        got = await client.get_prompt("order_fulfilment", {"order_no": "CO-00049"})
    assert "get_customer_order for CO-00049" in got.messages[0].content.text
