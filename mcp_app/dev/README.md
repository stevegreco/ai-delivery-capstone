# Test host

Try the MCP server's views in a normal browser, without Claude Desktop. For development only: it has no model, and a decision made here is really recorded.

    pnpm --dir mcp_app build            # after a change to a view, then restart the server
    uv run mcp-server --http 8765
    node mcp_app/dev/host.js            # [port] [mcp port], defaults 8790 and 8765

Open http://127.0.0.1:8790, or call a tool on load: `http://127.0.0.1:8790/?tool=show&args={"what":"readiness","id":"R26.10"}`.
