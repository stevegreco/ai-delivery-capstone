"""Start the MCP server the way Claude does and ask it two questions. Changes nothing, costs nothing.

    uv run python mcp_app/dev/check.py
"""

import shutil
import sys
from pathlib import Path

import anyio
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[2]


async def main() -> str | None:
    """What went wrong, if anything did."""
    uv = shutil.which("uv")
    if not uv:
        return "uv isn't installed, or isn't on your PATH."
    args = ["run", "--directory", str(ROOT), "mcp-server"]
    async with Client(stdio_client(StdioServerParameters(command=uv, args=args))) as client:
        tools = (await client.list_tools()).tools
        for name, given in (("list_projects", {}), ("search_evidence", {"question": "change policy"})):
            got = await client.call_tool(name, given)
            if got.is_error:
                return f"{name} failed: {got.content[0].text}"
            print(f"{name}: {got.content[0].text.splitlines()[0]}")
    print(f"OK: {len(tools)} tools.\ncommand: {uv}\nargs: {args}")
    return None


sys.exit(anyio.run(main))
