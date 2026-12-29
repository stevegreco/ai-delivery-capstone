# ADR 0014: Using the app from an AI assistant

- **Status:** Accepted, 2026-12-29. D1–D6 are Steve's decisions, D6 after his first try. B1–B8 are choices Claude made while building, and Steve approved them. B9 was added the same day, and Steve chose it. Drafted by Claude
- **Date:** 2026-12-29
- **Decider:** Steve Greco
- **Issue:** W8-18 (use the app from Claude)
- **Builds on:** [ADR 0003](0003-llm-provider.md) (provider isolation), [ADR 0008](0008-ui-stack.md) (the web app, no sign-in), [ADR 0010](0010-readiness-explanation.md) (risk acceptance), [ADR 0013](0013-agentic-test-execution.md) (the approval gate for test runs)

## Context

A reviewer who already works in an AI assistant has to leave it to see why a release is blocked or to decide on a draft. MCP (Model Context Protocol) lets an assistant call our functions as tools. Its MCP Apps extension lets a tool's result come with a view, an HTML page the assistant's app shows in the chat.

The rules, queries and gates already live in Python functions that the command line and the web app share. The hard part is the gate: a person must approve, and here a model sits between the person and the system.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1 | What it is | A second way in, over the same functions and database. The web app's code stays as it is | Replacing the web app; read-only answers |
| D2 | Dependencies | `mcp` (the server), `@modelcontextprotocol/ext-apps` (how a view talks to the assistant's app) and `esbuild` (packs a view into one file). The two JavaScript ones stay in `mcp_app/`, and the built file is committed, so running the server needs no Node | Only the Python SDK, with hand-written messaging |
| D3 | How a person decides | By clicking in the view. They type their name there; the assistant never fills it in | The name in the server's settings |
| D4 | What is in scope | Everything the app does: reviews, risk acceptance, drafting and test runs, the last three built last | Reviews only |
| D5 | Who writes drafts and plays the test agent | The user's own assistant, on its own usage, from our evidence and prompt. Our checks run on what it sends | A paid call from our server |
| D6 | How much to show | Answers are text. A view appears only when a person asks to see something or has a decision to make, one per question. Readiness is one small card, and a decision view leads with the decision, with the detail closed | A view for every lookup, as first built |

Choices made while building:

| # | Choice | Why |
|---|---|---|
| B1 | A decision needs a one-time ticket. The server sends it with the view, outside the text and data the model gets, and it names one item as it was on screen | Hiding the decision tools from the model is the assistant app's promise, not ours. The ticket is our own check |
| B2 | A client that says it can't show views gets no ticket and can't decide | Nobody could have clicked |
| B3 | Drafts from an assistant are never `OK`, only `FLAGGED` or `BLOCKED` | No second model compared them with their sources, so approving one needs a note |
| B4 | New drafts are refused while a person's edited draft waits for the same criterion | Otherwise a model could push a person's work out of the queue without a click |
| B5 | A test run started by an assistant can't be continued by our paid model | The person approved a run, not a cost. The run stays `APPROVED` until the assistant explains it. This is a check in `agent_runs.py`, outside the UI |
| B6 | Readiness, coverage, tracing, changes and risks work for every project. Drafts, reviews, test runs and document search work for REFERENCE only | The same limits as the web app |
| B7 | What a view draws travels in the hidden part of the result (`_meta`), beside the ticket. Lookup tools have no view, and one `show` tool draws any of them on request. If an app drops the hidden part, the view asks for it again, for `show` tools only | See "What the first try showed" |
| B8 | The server also offers a skill, `release-readiness`, which explains the decisions and rules. Anything the rules can state goes in a tool's reply first, and a skill never holds a protection | Not every app loads skills. In [our test](https://github.com/stevegreco/ai-delivery-capstone/blob/capstone-one-app/eval/readiness_skill/RESULTS.md) one added line in the tool did as much for correctness as the whole skill |
| B9 | Tickets are kept in Postgres, in `decision_ticket`, as hashes. Each works once and expires after 24 hours | See "Two copies of the server". Not chosen: signed tickets, which need a shared secret and still a shared record of the used ones; and reopening the item just before deciding, which drops the check that a person decides on what was on screen |

## What the first try showed

"Is R26.10 ready, and what would unblock it?" put three views in the chat, because the assistant made three lookups and each one drew a panel. Steve's word was "busy".

It also showed a bug. The view's data went in the result's `structuredContent`, and this app gave the model that instead of our text: 74,486 characters for one release. The model lost our wording, including the marks that say document text is data and not instructions. D6 and B7 are the answer. The same reply is now about 2,800 characters, and a test fails if any lookup or view fills `structuredContent` again.

We saw the app keep the hidden part with the result and not show it to the model. That it passes the hidden part to the view is what the MCP Apps rules say, and we have only seen it on our own test page.

## Two copies of the server

In Claude Desktop, clicks on Approve or Reject kept answering "This view is out of date". The app was running two copies of our server, started three seconds apart, and tickets were kept in each copy's memory. A click that reached the copy that hadn't opened the draft was refused, and asking Claude to open it again repeated the problem. We reproduced this with two processes. The app's log doesn't show which copy got each real click.

B9 is the answer: the copies already share the database. Tickets now also survive a restart of the server. A test starts two real processes, opens a risk in one and clicks in the other.

## What stops a model from approving

1. **The four decision tools are marked for the view only.** The assistant's app must not offer them to the model.
2. **The server refuses a client that doesn't declare support for views.**
3. **The ticket.** It is unguessable, works once within a day, fits one kind of decision on one item, and never appears in what the model reads.

If the app wrongly offered the tools to the model, 1 fails and 3 still holds. If it also showed the model the hidden part of a result, nothing here would hold.

**None of this stops an assistant that has a terminal on the same machine.** It could write its own client, claim to support views and read the ticket, or run `uv run review approve`. The server's instructions forbid it, and that is only an instruction. A real fix is sign-in, so that a decision belongs to a verified person. The app has none ([ADR 0008](0008-ui-stack.md)).

## Consequences

- The command line, the web app and the assistant give the same readiness decision, because all three call the same function. A decision made in the view shows in the web app at once.
- **Our citation checks cover what a tool returns, not how the assistant rewords it.** Replies carry the decision and the record IDs, and the instructions say to report them unchanged. An answer from `search_evidence` has not been through Ask's citation check, and the reply says so.
- **The reviewer's name is still a claim,** as in the web app.
- **The recorded model is the assistant app's own name,** marked "(reported)". The server isn't told which model ran, and the cost is unknown, not zero.
- **Some web app wording doesn't fit these records.** A draft page says the fact-check "gave no answer" when none ran. Approving an assistant's test run in the web app records it, then says it "was already done". Fixing either means changing the web app, which D1 rules out for this issue.
- It runs on the user's own machine. Using it on claude.ai would need a hosted server and sign-in.
