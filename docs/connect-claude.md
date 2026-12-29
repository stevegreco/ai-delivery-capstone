# Connect Claude to the app

How to set up the MCP server, so you can ask Claude about releases and decide on drafts in the chat. A person can follow this page, or an agent can.

## Give this to an agent

Open the repository in an agent that has a terminal, and paste:

> Set up this project's MCP server by following docs/connect-claude.md. Do the steps in order and run each check before the next step. Ask me before you change a file outside this repository, and before you run `rebuild-db` on a database that already holds data. Never approve, reject or accept anything to test it. At the end, tell me what works, what you changed and what I still have to do.

## How it runs

The MCP server is a small program of its own, not part of the web app. Claude starts it on your machine when Claude starts, and stops it at the end. They talk over standard input and output, so there is no port and no hosting.

```
Browser  →  web app (localhost:8000) ─┐
                                      ├→  same Python functions  →  same Postgres
Claude   →  MCP server ───────────────┘
```

- **It needs Postgres.** It doesn't need the web app, except for the "Open in the web app" links.
- **It needs no API key.** The user's own Claude does the writing.
- **Both work on the same records.** A decision made in the chat is real, and shows in the web app at once.
- **The views** are one built file, `src/delivery_assurance/mcp_server/app.html`, which is committed. Running the server needs no Node.

Why it is built this way: [ADR 0014](adr/0014-app-inside-an-assistant.md).

## Set it up

You need `git`, [uv](https://docs.astral.sh/uv/) and Docker. Run everything from the repository's root.

**1. Settings.** If there is no `.env`, copy the example:

```bash
cp .env.example .env
```

An agent has to ask the person to do this: this repository blocks agents from writing `.env`. If port 5432 is taken, set `DB_PORT=5433` and use `:5433` in `DATABASE_URL`. Leave the API key empty.

**2. Python packages.**

```bash
uv sync --locked
```

**3. Database.** Start it, then see whether it answers:

```bash
docker compose up -d --wait
```

```bash
uv run python -m delivery_assurance.db
```

In a second checkout or a git worktree, skip the first command. Copy the settings from the first checkout, so that both use one database.

**4. Data.** Only for a new, empty database. The second command downloads a small search model the first time (about 70 MB).

```bash
uv run rebuild-db
```

```bash
uv run index-docs
```

**5. Check the server.** This starts it as Claude would, asks it two questions and changes nothing. It ends with `OK` and the exact command and arguments for step 6.

```bash
uv run python mcp_app/dev/check.py
```

**6. Tell Claude about it.** Pick the app you use.

*Claude Desktop, which shows the views.* Open Settings → Developer → Edit Config. On a Mac the file is `~/Library/Application Support/Claude/claude_desktop_config.json`. Make a copy of it first. Then add this entry and keep everything else in the file:

```json
{
  "mcpServers": {
    "delivery-assurance": {
      "command": "/full/path/to/uv",
      "args": ["run", "--directory", "/full/path/to/ai-delivery-capstone", "mcp-server"]
    }
  }
}
```

Use full paths, because Claude Desktop doesn't read your shell's settings. Then quit it completely (Cmd+Q) and open it again.

*Claude Code in a terminal, which gives text answers only.* It can't show views, so nobody can decide on anything there.

```bash
claude mcp add --scope user delivery-assurance -- uv run --directory "$PWD" mcp-server
```

**7. Try it** in a new chat:

| Ask | You should get |
|---|---|
| Is R26.10 ready, and what would unblock it? | A short text answer that says BLOCKED, and no view |
| Show me the readiness of R26.10. | One small card |
| What isn't covered in Set B? | An answer about release RC-2026.10 |

More to ask: [mcp_app/README.md](../mcp_app/README.md#things-to-ask).

## The skill

The server also offers a skill, `release-readiness`, which explains what the decisions and rules mean. Everything works without it.

| Where | Does it load? |
|---|---|
| Claude Code, with the server added by `claude mcp add` | Yes, from version 2.1.332. Type `/delivery-assurance:release-readiness`, or ask about a release |
| A server listed in `claude_desktop_config.json` | No, by [Claude Code's documentation](https://code.claude.com/docs/en/mcp) |
| `claude -p` | No |

If it doesn't appear in Claude Code, check that `ANTHROPIC_BASE_URL` isn't set.

## What a new database doesn't have

The source data is in the repository. AI drafts, a person's decisions and the AI's clarity ratings are not: they live only in the database where they were made. So on a new one:

- The review queue is empty until Claude drafts something. Try "Draft tests for AC-0092".
- Counts can differ from another machine's. An approved test that exists only there covers a requirement there and not here.

## If something is wrong

| What you see | Why, and what to do |
|---|---|
| "DATABASE_URL is not set" | There is no `.env` in the folder that `--directory` names. Do step 1 there |
| "The database doesn't answer" | Postgres isn't running, or the port in `DATABASE_URL` isn't the one Docker uses. Do step 3 |
| "The database has no data yet" | Do step 4. If it held data before, ask first: the tables may only be out of date |
| Claude Desktop doesn't list the server | The file isn't valid JSON, a path isn't a full one, or the app wasn't quit completely. On a Mac the log is `~/Library/Logs/Claude/mcp-server-delivery-assurance.log` |
| A change in the code doesn't show | The server reads its code and views once, at the start. Restart Claude |
| "Open in the web app" goes nowhere | Install the web app's packages once with `pnpm --dir ui install`, then run `uv run serve`. If it isn't at `http://localhost:8000`, set `ASSURANCE_APP_URL` |
| A click answers "This view is out of date" | The decision was already sent, or the item was opened more than a day ago. Ask Claude to show it again. If it happens on every click, Claude is still running the server from before Dec 29: quit it completely (Cmd+Q) and open it again |
| A view says it can't record a decision | It is an old view shown again. Ask Claude to show the item again |

## Remove it

Delete the `delivery-assurance` entry from the config file and restart Claude Desktop, or run `claude mcp remove --scope user delivery-assurance`. The data stays.
