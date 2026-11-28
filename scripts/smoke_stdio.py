"""Start the real server as a stdio subprocess and call one tool, like Claude Desktop does.

Usage: python scripts/smoke_stdio.py [path/to/demo.db]
"""

from __future__ import annotations

import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main(db_path: str) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "ifs_erp_mcp.server"],
        env={**os.environ, "IFS_MCP_DB_PATH": db_path},
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = [t.name for t in (await session.list_tools()).tools]
        result = await session.call_tool("supplier_performance", {})
        assert not result.isError, result
        print(f"tools: {', '.join(sorted(tools))}")
        print(f"supplier_performance: {len(result.structuredContent['suppliers'])} suppliers")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "data/demo.db"))
