"""Claude agent that answers scenario questions through a real MCP client session.

For every question the agent:

1. builds the FastMCP server around the harness' :class:`ToolRunner` (so guardrails and
   the audit log are exactly what a production client would hit),
2. opens an in-memory MCP client session and lists the tools,
3. runs a tool-use loop with the Anthropic Messages API, forwarding each ``tool_use``
   block to ``session.call_tool``, until the model stops asking for tools.

The Anthropic client is injected, so tests drive the loop with a fake client and CI never
needs an API key. A real run needs ``ANTHROPIC_API_KEY`` and ``pip install .[claude]``.
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

from mcp import ClientSession
from mcp.shared.memory import create_connected_server_and_client_session

from .scoring import ToolCall
from .server import ToolRunner, build_server

DEFAULT_MODEL = "claude-sonnet-4-5"
SYSTEM_PROMPT = (
    "You are an ERP analyst with read-only access to IFS ERP data through tools. "
    "Answer the user's business question using the tools; never guess numbers. "
    "Reply with a short, factual answer that includes the key ids, names and figures. "
    "Today's date for 'overdue' questions is given in the question when it matters."
)


def _tool_schema(tool: Any) -> dict[str, Any]:
    return {
        "name": tool.name,
        "description": tool.description or "",
        "input_schema": tool.inputSchema,
    }


def _result_text(result: Any) -> str:
    if result.structuredContent is not None:
        return json.dumps(result.structuredContent)
    return "\n".join(getattr(c, "text", "") for c in result.content)


class ClaudeAgent:
    """Tool-use loop over MCP. ``client`` must expose ``messages.create`` (Anthropic SDK)."""

    def __init__(
        self,
        client: Any | None = None,
        model: str | None = None,
        max_turns: int = 8,
        max_tokens: int = 1024,
    ) -> None:
        self.model = model or os.environ.get("IFS_EVAL_MODEL", DEFAULT_MODEL)
        self.name = f"claude:{self.model}"
        self.max_turns = max_turns
        self.max_tokens = max_tokens
        self._client = client
        self.usage = {"input_tokens": 0, "output_tokens": 0}

    @property
    def client(self) -> Any:
        if self._client is None:
            try:
                import anthropic
            except ImportError as exc:  # pragma: no cover - depends on install extras
                raise RuntimeError("pip install 'ifs-erp-mcp-server[claude]'") from exc
            self._client = anthropic.Anthropic()
        return self._client

    def run(self, question: str, runner: ToolRunner) -> tuple[list[ToolCall], str]:
        return asyncio.run(self._run(question, runner))

    async def _run(self, question: str, runner: ToolRunner) -> tuple[list[ToolCall], str]:
        server = build_server(runner=runner)
        async with create_connected_server_and_client_session(server) as session:
            return await self._loop(question, session)

    async def _loop(self, question: str, session: ClientSession) -> tuple[list[ToolCall], str]:
        tools = [_tool_schema(t) for t in (await session.list_tools()).tools]
        messages: list[dict[str, Any]] = [{"role": "user", "content": question}]
        calls: list[ToolCall] = []
        answer = ""
        for _ in range(self.max_turns):
            resp = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=SYSTEM_PROMPT,
                tools=tools,
                messages=messages,
            )
            self._count(resp)
            text = [b.text for b in resp.content if b.type == "text"]
            if text:
                answer = "\n".join(text).strip()
            uses = [b for b in resp.content if b.type == "tool_use"]
            if resp.stop_reason != "tool_use" or not uses:
                return calls, answer
            messages.append({"role": "assistant", "content": [_block(b) for b in resp.content]})
            results = []
            for use in uses:
                calls.append(ToolCall(use.name, dict(use.input)))
                result = await session.call_tool(use.name, dict(use.input))
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": use.id,
                        "content": _result_text(result),
                        "is_error": bool(result.isError),
                    }
                )
            messages.append({"role": "user", "content": results})
        return calls, answer or "stopped: max turns reached"

    def _count(self, resp: Any) -> None:
        usage = getattr(resp, "usage", None)
        for key in self.usage:
            self.usage[key] += int(getattr(usage, key, 0) or 0)


def _block(b: Any) -> dict[str, Any]:
    if b.type == "tool_use":
        return {"type": "tool_use", "id": b.id, "name": b.name, "input": dict(b.input)}
    return {"type": "text", "text": b.text}
