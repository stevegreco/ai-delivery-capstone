# AI Delivery Assurance Copilot

Is this release ready, and what evidence says so? This project answers that from a delivery team's own records: requirements, acceptance criteria, tests, test runs, defects, changes and policy documents. Fixed rules make the decision, and every reason names its records. AI does the work around it, such as checking whether criteria are clear, drafting tests and answering questions from the documents. It cites its sources, and a person approves what it drafts. It is a learning project: the aim is a system whose every part can be explained and defended.

## How it works

```
  Sources       CSV files, Jira, Kanban and portfolio exports, policy PDFs
     |
  Adapters      one per project
     |
  Postgres      one delivery model for every project, plus document search
     |          (keywords and pgvector)
     |
     +-- Fixed rules, no AI        +-- AI features
     |     traceability            |     clarity check for criteria
     |     test coverage           |     drafted criteria and tests, with sources
     |     change impact           |     answers from the documents, with citations
     |     release readiness       |     explanation of a readiness decision
     |                             |     test-run agent, behind an approval gate
     |                             |
     +--------------+--------------+
                    |
  Three ways in     Records view (web app): every record and its evidence
                    Guided view (web app): one next decision at a time
                    MCP server: the same functions from Claude, with views in the chat
```

- **AI never decides readiness.** It can explain the decision, not change it.
- **Drafts don't count until a person approves them.** An agent's test run needs approval too.
- **Every model call is logged** with its tokens, latency and cost.
- **The model is chosen per task,** the cheapest one that did the job well enough ([ADR 0007](docs/adr/0007-model-per-task.md)).

## Quick start

You need `git`, [uv](https://docs.astral.sh/uv/) and Docker, and [pnpm](https://pnpm.io) for the web app. Run everything from the repository's root.

```bash
cp .env.example .env                # settings; if port 5432 is taken, see the notes in it
uv sync                             # Python packages
docker compose up -d --wait         # Postgres with pgvector
uv run rebuild-db                   # load every project
uv run index-docs                   # index the documents; downloads a small search model once
pnpm --dir ui install               # the web app's design system
uv run serve                        # http://localhost:8000
```

The rules, the search and the web app work without an API key. The app's own AI features need `ANTHROPIC_API_KEY` in `.env`, and they cost money.

To use it from Claude, follow [docs/connect-claude.md](docs/connect-claude.md). That needs no API key: your own Claude does the writing. [Things to ask](mcp_app/README.md#things-to-ask) has examples.

Run the tests. They are free and make no model calls:

```bash
uv run pytest -n 4
```

## How well it works

The final evaluation passed 23 of 30 test questions. [The report](eval/results/final-evaluation.md) says why the other seven failed and what the score doesn't show. The other results are in [eval/results/](eval/results/).

## Where to look

| Path | What is there |
|---|---|
| [docs/sow.md](docs/sow.md) | The scope and what counts as done |
| [docs/plan/ROADMAP.md](docs/plan/ROADMAP.md) | The plan and its current state |
| [docs/adr/](docs/adr/) | The decisions, with the options that were not chosen |
| [docs/connect-claude.md](docs/connect-claude.md) | Setting up the MCP server |
| [demo/README.md](demo/README.md) | One changed rule, followed from start to finish |
| [learn/](learn/) | Lessons on how each part works and why |
| [src/delivery_assurance/](src/delivery_assurance/) | The code |

The dataset in `Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset/` was supplied for the capstone and is read-only.
