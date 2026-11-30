"""ClaudeAgent tool-use loop, driven by a fake Anthropic client over a real MCP session."""

from types import SimpleNamespace as NS

from ifs_erp_mcp.audit import AuditLog
from ifs_erp_mcp.claude_agent import ClaudeAgent
from ifs_erp_mcp.connectors import DemoConnector
from ifs_erp_mcp.server import ToolRunner


def _text(t):
    return NS(type="text", text=t)


def _use(id_, name, args):
    return NS(type="tool_use", id=id_, name=name, input=args)


def _resp(stop, *blocks):
    return NS(stop_reason=stop, content=list(blocks), usage=NS(input_tokens=10, output_tokens=5))


class FakeClient:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.messages = self

    def create(self, **kwargs):
        # snapshot: the agent mutates the list after the call
        self.requests.append(kwargs | {"messages": list(kwargs["messages"])})
        return self.responses.pop(0)


def _runner(demo_db, tmp_path):
    return ToolRunner(DemoConnector(demo_db), AuditLog(tmp_path / "audit.jsonl"))


def test_loop_forwards_tool_use_through_mcp_and_returns_final_text(demo_db, tmp_path):
    client = FakeClient(
        _resp(
            "tool_use", _text("Checking."), _use("t1", "get_inventory_level", {"part_no": "P-104"})
        ),
        _resp("end_turn", _text("29 available.")),
    )
    agent = ClaudeAgent(client=client, model="fake-model")
    calls, answer = agent.run("How many P-104?", _runner(demo_db, tmp_path))

    assert [c.tool for c in calls] == ["get_inventory_level"]
    assert answer == "29 available."
    assert agent.name == "claude:fake-model"
    assert agent.usage == {"input_tokens": 20, "output_tokens": 10}
    # the tool list came from the MCP session
    names = {t["name"] for t in client.requests[0]["tools"]}
    assert "supplier_performance" in names
    assert all("input_schema" in t for t in client.requests[0]["tools"])
    # the second request carries the real tool result
    result = client.requests[1]["messages"][-1]["content"][0]
    assert result["tool_use_id"] == "t1" and not result["is_error"]
    assert '"total_available": 29' in result["content"]
    # the call went through the shared runner, so it is audited
    assert len((tmp_path / "audit.jsonl").read_text().splitlines()) == 1


def test_invalid_tool_input_is_returned_to_the_model_as_an_error(demo_db, tmp_path):
    client = FakeClient(
        _resp("tool_use", _use("t1", "search_customer_orders", {"status": "Shipped"})),
        _resp("end_turn", _text("Unknown status.")),
    )
    calls, answer = ClaudeAgent(client=client).run("Shipped orders?", _runner(demo_db, tmp_path))
    result = client.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] and "Invalid input" in result["content"]
    assert answer == "Unknown status." and len(calls) == 1


def test_loop_stops_after_max_turns(demo_db, tmp_path):
    loop = [_resp("tool_use", _use(f"t{i}", "supplier_performance", {})) for i in range(3)]
    agent = ClaudeAgent(client=FakeClient(*loop), max_turns=3)
    calls, answer = agent.run("?", _runner(demo_db, tmp_path))
    assert len(calls) == 3 and answer == "stopped: max turns reached"


def test_model_defaults_to_env(monkeypatch):
    monkeypatch.setenv("IFS_EVAL_MODEL", "claude-x")
    assert ClaudeAgent(client=object()).model == "claude-x"
