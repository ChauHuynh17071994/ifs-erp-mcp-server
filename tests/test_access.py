"""Role-based tool access: registration per role, runtime refusal and audit."""

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from ifs_erp_mcp.access import ALL_TOOLS, ROLE_ENV, ROLE_TOOLS, AccessDenied, AccessPolicy
from ifs_erp_mcp.audit import AuditLog
from ifs_erp_mcp.connectors import DemoConnector
from ifs_erp_mcp.server import ToolError, ToolRunner, build_server


def test_default_role_is_admin_with_every_tool(monkeypatch):
    monkeypatch.delenv(ROLE_ENV, raising=False)
    policy = AccessPolicy.for_role()
    assert policy.role == "admin" and policy.tools == frozenset(ALL_TOOLS)


def test_role_from_env_is_case_insensitive(monkeypatch):
    monkeypatch.setenv(ROLE_ENV, " Buyer ")
    assert AccessPolicy.for_role().role == "buyer"


def test_unknown_role_is_rejected():
    with pytest.raises(ValueError, match="unknown role 'cfo'"):
        AccessPolicy.for_role("cfo")


def test_every_role_only_names_known_tools():
    for tools in ROLE_TOOLS.values():
        assert tools <= set(ALL_TOOLS)


def test_buyer_cannot_see_sales_orders():
    policy = AccessPolicy.for_role("buyer")
    assert not policy.allows("search_customer_orders")
    with pytest.raises(AccessDenied, match="role 'buyer'"):
        policy.check("search_customer_orders")


def test_runner_refuses_and_audits_denied_calls(demo_db, tmp_path):
    audit = AuditLog(tmp_path / "audit.jsonl")
    runner = ToolRunner(DemoConnector(demo_db), audit, AccessPolicy.for_role("sales"))
    with pytest.raises(ToolError, match="not available for role 'sales'"):
        runner.run("supplier_performance")
    assert runner.run("get_inventory_level", part_no="P-101")["found"]
    statuses = [(e["tool"], e["status"]) for e in audit.entries()]
    assert statuses == [("supplier_performance", "denied"), ("get_inventory_level", "ok")]
    assert audit.entries()[0]["error"] == "sales"


@pytest.mark.parametrize("role", sorted(ROLE_TOOLS))
async def test_server_registers_only_the_roles_tools(role, demo_db, tmp_path):
    server = build_server(demo_db, tmp_path / "audit.jsonl", role=role)
    async with create_connected_server_and_client_session(server) as client:
        listed = {t.name for t in (await client.list_tools()).tools}
    assert listed == ROLE_TOOLS[role]


async def test_prompts_need_all_their_tools(demo_db, tmp_path):
    server = build_server(demo_db, tmp_path / "audit.jsonl", role="sales")
    async with create_connected_server_and_client_session(server) as client:
        prompts = {p.name for p in (await client.list_prompts()).prompts}
    # order_fulfilment also needs list_open_purchase_orders, which sales does not have
    assert prompts == set()

    server = build_server(demo_db, tmp_path / "audit.jsonl", role="planner")
    async with create_connected_server_and_client_session(server) as client:
        prompts = {p.name for p in (await client.list_prompts()).prompts}
    assert prompts == {"shortage_check", "order_fulfilment"}
