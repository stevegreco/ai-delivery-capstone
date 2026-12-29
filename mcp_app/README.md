# The app inside an AI assistant

`src/delivery_assurance/mcp_server/` is the server. This folder holds its views, built into one file, `mcp_server/app.html`, which is committed. Why it is built this way: [ADR 0014](../docs/adr/0014-app-inside-an-assistant.md).

## Connect it to Claude

[docs/connect-claude.md](../docs/connect-claude.md) has the steps, a prompt to give an agent, and what to do when something is wrong.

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
- Which model does each AI job use, and why?
- What have the AI features cost so far, and how much came from the cache?
- How good is the search?

## Change a view

    pnpm --dir mcp_app install
    pnpm --dir mcp_app build

A test fails if `app.html` doesn't match its source. To try a view without Claude Desktop, see [dev/README.md](dev/README.md).
