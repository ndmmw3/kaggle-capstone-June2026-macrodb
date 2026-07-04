"""
mcp_client_demo.py — proves the MCP server works end to end.

Launches mcp_server.py as a subprocess over stdio, connects as an MCP client,
asks the server what tools it offers (discovery over the protocol — NOT
hardcoded), then calls each one and prints the result. This is the clean,
screen-recordable demonstration that the macro-data tools are now a real,
discoverable MCP service.

Run:  python mcp_client_demo.py
Needs: pip install "mcp[cli]"  and  data/observations.csv
"""

import asyncio
import json
import os

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "mcp_server.py")


async def main():
    # Tell the client how to start the server (as a python subprocess, stdio).
    params = StdioServerParameters(command="python", args=[SERVER])

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # 1) DISCOVERY — ask the server what it offers. Nothing hardcoded.
            print("=" * 60)
            print("TOOLS DISCOVERED FROM THE MCP SERVER")
            print("=" * 60)
            tools = await session.list_tools()
            for t in tools.tools:
                print(f"  • {t.name}: {t.description.splitlines()[0]}")

            # 2) CALL list_series
            print("\n" + "=" * 60)
            print("CALL: list_series()")
            print("=" * 60)
            res = await session.call_tool("list_series", {})
            data = json.loads(res.content[0].text)
            print(f"  → {len(data['series'])} series available")
            for s in data["series"][:5]:
                print(f"     {s['fred_id']:14s} {s['label']}  ({s['theme']})")
            print("     ...")

            # 3) CALL compute_stat
            print("\n" + "=" * 60)
            print("CALL: compute_stat(fred_id='GDPC1', stat='cagr', start='2020-01-01')")
            print("=" * 60)
            res = await session.call_tool(
                "compute_stat",
                {"fred_id": "GDPC1", "stat": "cagr", "start": "2020-01-01"})
            print("  →", res.content[0].text)

            # 4) CALL get_series
            print("\n" + "=" * 60)
            print("CALL: get_series(fred_id='UNRATE', start='2024-01-01')")
            print("=" * 60)
            res = await session.call_tool(
                "get_series", {"fred_id": "UNRATE", "start": "2024-01-01"})
            data = json.loads(res.content[0].text)
            pts = data.get("points", [])
            print(f"  → {len(pts)} observations returned")
            if pts:
                print(f"     first: {pts[0]}   last: {pts[-1]}")

            print("\n" + "=" * 60)
            print("MCP server verified: tools discovered and called over the protocol.")
            print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
