"""The app for AI assistants (W8-18): an MCP server and the views it shows inside a chat.

    uv run mcp-server                 over stdio, as Claude Desktop starts it
    uv run mcp-server --http 8765     over HTTP on this machine, for the test host in mcp_app/dev

A third front end over the same core as the command line and the web app. Like the web app, it
decides nothing: every tool calls a function they already use.

    core.py      what every slice shares: replies, tickets, connections, links to the web app
    server.py    puts the slices together
    the rest     one file per slice, each with the tools and the text Claude reads
    app.html     the views, built from mcp_app/ (`pnpm --dir mcp_app build`)

Who may do what:
  - Claude may read everything here, and write drafts and proposals that wait for a person.
  - Only a person may decide. A decision tool is hidden from the model (visibility "app"), refuses a
    client that can't show views, and needs a ticket that only the view on screen was given.
"""
