"""Start the real server as a stdio subprocess and call one tool, like Claude Desktop does.

Usage:
  python scripts/smoke_stdio.py [path/to/demo.db]    # local install
  python scripts/smoke_stdio.py --docker IMAGE        # docker run -i --rm IMAGE
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def server_params(db_path: str, image: str | None) -> StdioServerParameters:
    if image:
        # the image ships its own seeded database; nothing from the host is mounted
        return StdioServerParameters(command="docker", args=["run", "-i", "--rm", image])
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "ifs_erp_mcp.server"],
        env={**os.environ, "IFS_MCP_DB_PATH": db_path},
    )


async def main(params: StdioServerParameters) -> None:
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = [t.name for t in (await session.list_tools()).tools]
        result = await session.call_tool("supplier_performance", {})
        assert not result.isError, result
        print(f"tools: {', '.join(sorted(tools))}")
        print(f"supplier_performance: {len(result.structuredContent['suppliers'])} suppliers")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("db", nargs="?", default="data/demo.db")
    p.add_argument("--docker", metavar="IMAGE", default=None)
    a = p.parse_args()
    asyncio.run(main(server_params(a.db, a.docker)))
