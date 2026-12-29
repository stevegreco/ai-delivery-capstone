# The app inside an AI assistant

`src/delivery_assurance/mcp_server/` is the server. This folder holds its views, built into one file, `mcp_server/app.html`, which is committed. Why it is built this way: [ADR 0014](../docs/adr/0014-app-inside-an-assistant.md).

## Connect it to Claude Desktop

The database must be running and `.env` must exist, as for the web app. In Claude Desktop, open Settings → Developer → Edit Config and add this, with your own paths (`which uv` gives the first):

```json
{
  "mcpServers": {
    "delivery-assurance": {
      "command": "/path/to/uv",
      "args": ["run", "--directory", "/path/to/ai-delivery-capstone", "mcp-server"]
    }
  }
}
```

Restart Claude Desktop. Run the web app too (`uv run serve`) if you want its links to work. Set `ASSURANCE_APP_URL` if it isn't at `http://localhost:8000`.

## Things to ask

Answers come as text. Say "show me" to get a view.

- What projects do we have, and which releases are blocked?
- Is R26.10 ready? What would unblock it?
- What isn't covered in Set B?
- Why is REQ-059 not covered?
- What does CR-011 affect?
- Show me the review queue.
- Show me the readiness of R26.10.
- Draft tests for AC-0092.
- Run a test for REQ-077.

## Change a view

    pnpm --dir mcp_app install
    pnpm --dir mcp_app build

A test fails if `app.html` doesn't match its source. To try a view without Claude Desktop, see [dev/README.md](dev/README.md).
