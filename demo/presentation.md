# Presentation demo script

A ten-minute talk: about six minutes of slides, about three of live demo inside Claude, and a short close. The slides are a separate deck; this page is the demo, with the exact questions to type and what each should show.

The demo makes one point: the same system that has a web app can be used from an AI assistant, in plain words, and a person still makes every decision.

## Before the talk

The demo assumes a fresh instance: a new checkout and an empty database, loaded from the repository. Nothing in it depends on AI drafts, ratings or a token log made on another machine. No API key is needed.

Do these in order, from the repository's root.

1. **Set up the instance** as the [README](../README.md#quick-start) describes:

   ```bash
   cp .env.example .env
   ```

   ```bash
   uv sync
   ```

   ```bash
   docker compose up -d --wait
   ```

   ```bash
   uv run rebuild-db
   ```

   ```bash
   uv run index-docs
   ```

   ```bash
   pnpm --dir ui install
   ```

2. **Connect Claude Desktop** as [docs/connect-claude.md](../docs/connect-claude.md) describes, then quit Claude completely (Cmd+Q) and open it again. The server reads its code once, when Claude starts.
3. **Check the server:**

   ```bash
   uv run python mcp_app/dev/check.py
   ```

   It ends with `OK` and the number of tools.
4. **Start the web app,** for the first half-minute of the demo and as the fallback:

   ```bash
   uv run serve
   ```

   Open two tabs: `http://localhost:8000/p/REFERENCE/releases/R26.10` (Records) and `http://localhost:8000/guided/p/REFERENCE/R26.10` (Guided).
5. **Open a new chat in Claude Desktop** and check that the `delivery-assurance` server is listed and on.
6. **Rehearse step 5 with a different criterion.** An approval can't be undone, and it survives `rebuild-db`. Rehearse with "Draft a test for AC-0015", and keep AC-0067 for the talk. After that rehearsal the release shows four requirements without a test, not five. To go back to five, empty the database with `docker compose down -v` and repeat step 1 from `docker compose up`.

## Part 1: the web app (30 seconds)

- **Records tab:** the release page for R26.10. Say: "This is the classic interface. Everything is here, and I have to know where to look."
- **Guided tab:** the same release as one decision at a time. Say: "This one leads me. The next step is the same step the rules worked out."
- Then switch to Claude: "And this is the same system with no app open."

## Part 2: inside Claude (about 3 minutes)

Type each question as written. The **Shows** column says what each step is for:

- **View**: the MCP app. A panel opens in the chat. These are the steps that show the app inside Claude, so pause on them.
- **Text**: Claude answers in words from a tool's reply. No panel opens.

A view opens only when you say "show me" or have a decision to make, so the wording of each question matters.

| # | Shows | Type this | What you should see | What to say |
|---|---|---|---|---|
| 1 | Text | Is R26.10 ready, and what would unblock it? | `BLOCKED`. Five open defects and five requirements without an active test, each with its IDs. A list of next steps that includes "draft a test from AC-0067" for REQ-021 | Claude reports the decision. It doesn't make one: fixed rules do. Every fact has a record ID I can check |
| 2 | **View** | Show me the readiness of R26.10. | One small card in the chat: the decision, what blocks it, and the next step | This is the MCP app: the server sent a view with its answer, and Claude's app drew it. One card, not a dashboard |
| 3 | Text | What do our documents say should happen after a payment timeout? Can checkout retry right away? | An answer that cites DOC-01 §2 and DOC-02 §2: reconcile the payment state before a second attempt | This is the hybrid search. Only current documents were searched |
| 3b | Text | Now include archived documents. | The archived DOC-98 §2 comes back **first**, marked as no longer approved and superseded by DOC-01 | Similarity can't tell old from current, so the filter runs before ranking. This is why |
| 4 | **View** | Show me what CR-901 affects in the DEMO project. | A view of the refund window change: three criteria and two tests to rewrite, one story to check, and TC-901 and TC-902 marked out of date because their passes are older than the change | No model worked this out. It is a query over the links, and Claude put it into words |
| 5 | Text | Draft a test for AC-0067. | Claude asks the server for a brief (the rules and the evidence), writes one to five tests, and sends them back. The reply lists the saved drafts, such as `T1`, with their open questions. Takes up to a minute | Claude is writing this on its own usage: the server called no paid model. It got the same rules and evidence the app's own drafting uses, and the server's checks ran on what came back. Nothing counts yet |
| 5b | **View**, with a decision | Show me the first draft. | A view in the chat: the drafted test, its source and its checks, with a name field, a note field and Approve and Reject buttons | Type your name and a short note, such as "Compared with DOC-02 section 5", then click **Approve**. The note is required because no AI fact-check ran on a draft the assistant wrote. Say: "Claude can't press this button. The decision tools are offered to the view, not to the model, and each click needs a one-time ticket the model never sees" |
| 5c | Text | Is R26.10 ready now? | Still `BLOCKED`, with one requirement fewer in the "no active test" group: REQ-021 is covered | An approved AI test is real coverage, and it took a person to make it count |
| 6 | Text | Which model does each AI job use and why, and how well do the AI features score? | Sonnet 5.6 for drafting tests and checking criteria, Haiku 5.5 for the rest, each with its reason. 23 of 30 test questions passed, search found the right documents 95% of the time, and no planted instruction was obeyed. The token log is empty on a fresh instance, and the reply says so | The model is chosen per task, on evidence. The scores come from result files in the repository. The cost figures on my slide come from the token log of the machine the system was built on: one row per model call |

If time is short, drop 2 and 5c. Step 5 is the slow one: to save a minute, ask its question before the talk and start the demo's step 5 at "Show me the first draft". Steps 5 and 5b matter most for the MCP app: the assistant does the writing, and a person decides inside the chat.

## If something goes wrong

| What you see | Do this |
|---|---|
| Claude doesn't call the tools | Say "use the delivery-assurance tools" once. If the server isn't listed, go to the fallback |
| Claude writes a test in the chat without saving it | Say "save it as a draft with the delivery-assurance tools" |
| "This view is out of date" on a click | Ask "show me that draft again" and click once |
| A reply is slow | Keep talking from the "What to say" column. Don't retype the question |
| The draft can't be approved as it stands | Ask "show me the review queue" and open one marked "ready to decide", or reject it with a note: a rejection shows the gate just as well |
| Claude or the server is down | Use the web app tabs: the release page for steps 1, 2 and 5c, `/ask` for step 3 (tick "include archived"), `/p/DEMO/changes` for step 4, `/review` for step 5b, `/quality` for step 6 |

## Extra questions, if someone asks

- What projects do we have, and which releases are blocked?
- What isn't covered in Set B? (A Kanban project, loaded through a mapping file.)
- Why is REQ-059 not covered?
- Which risks in R26.10 could a person accept?
- Which tests could run for REQ-077? (A run is a mock: it replays a recorded one, a person approves it first, and it never counts as release evidence.)

## What the demo does not show

- Sign-in. The reviewer's name is typed, as in the web app.
- A real test runner. The agent's runs replay recorded runs.
- Drafting from Claude on the other projects. It works on the reference project only.
- The app's own AI features: clarity ratings, drafts checked by a second model, release summaries, and the token log. They need an API key and cost money, so a fresh instance has none of their output.
