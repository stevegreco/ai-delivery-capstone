# Presentation demo script

A ten-minute talk: about six minutes of slides, about three of live demo inside Claude, and a short close. The slides are a separate deck; this page is the demo, with the exact questions to type and what each should show.

The demo makes one point: the same system that has a web app can be used from an AI assistant, in plain words, and a person still makes every decision.

## Before the talk

Do these in order. Each takes under a minute.

1. **Update the checkout that Claude Desktop runs.** The server reads its code once, when Claude starts. Open `claude_desktop_config.json`, note the folder after `--directory`, pull `main` there, then quit Claude completely (Cmd+Q) and open it again. An older copy of the server answers with different tools and much longer replies.
2. **Start the database** and check the server:

   ```bash
   docker compose up -d --wait
   ```

   ```bash
   uv run python mcp_app/dev/check.py
   ```

   The second command ends with `OK` and the number of tools.
3. **Start the web app,** for the first half-minute of the demo and as the fallback:

   ```bash
   uv run serve
   ```

   Open three tabs: `http://localhost:8000/p/REFERENCE/releases/R26.10` (Records), `http://localhost:8000/guided` (Guided) and `http://localhost:8000/quality` (AI quality).
4. **Open a new chat in Claude Desktop** and check that the `delivery-assurance` server is listed and on.
5. **Close and reopen Claude after pulling,** or it won't have the `get_ai_quality` tool that step 5 uses.
6. **Rehearse with a different draft.** Step 4 below approves draft `T72`, and an approval can't be undone. Rehearse with `T6295`, and keep `T72` for the talk. If `T72` is already approved, use `T73` or `T74` and skip the "ask again" line.

## Part 1: the web app (30 seconds, during the "interfaces" slide)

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
| 1 | Text | Is R26.10 ready, and what would unblock it? | `BLOCKED`. Five open defects and four requirements without an active test, each with its IDs. A list of next steps that starts with "check the drafted test T72, T73, T74" for REQ-021 | Claude reports the decision. It doesn't make one: fixed rules do. Every fact has a record ID I can check |
| 1b | **View** | Show me the readiness of R26.10. | One small card in the chat: the decision, what blocks it, and the next step | This is the MCP app: the server sent a view with its answer, and Claude's app drew it. One card, not a dashboard |
| 2 | Text | What do our documents say should happen after a payment timeout? Can checkout retry right away? | An answer that cites DOC-02 §2: reconcile the payment state before a second attempt | This is the hybrid search. Only current documents were searched |
| 2b | Text | Now include archived documents. | The archived DOC-98 §2 comes back **first**, marked as no longer approved and superseded by DOC-01 | Similarity can't tell old from current, so the filter runs before ranking. This is why |
| 3 | **View** | Show me what CR-901 affects in the DEMO project. | A view of the refund window change: three criteria and two tests to rewrite, one story to check, and TC-901 and TC-902 marked out of date because their passes are older than the change | No model worked this out. It is a query over the links, and Claude put it into words |
| 4 | **View**, with a decision | Show me draft T72. | A view in the chat: the drafted test, its source and its checks, with a name field, a note field and Approve and Reject buttons | Type your name and a short note, such as "Checked against DOC-06", then click **Approve**. The note is required because the draft still has open questions. Say: "Claude can't press this button. The decision tools are offered to the view, not to the model, and each click needs a one-time ticket the model never sees" |
| 4b | Text | Is R26.10 ready now? | Still `BLOCKED`, with one requirement fewer in the "no active test" group: REQ-021 is covered | An approved AI test is real coverage, and it took a person to make it count |
| 5 | Text | Which model does each AI job use and why, and what have the AI features cost so far? | Sonnet 5.6 for drafting tests and checking criteria, Haiku 5.5 for the rest, each with its reason. Then the log: about 7,100 calls, about $19 in all with every evaluation included, and 54% of input tokens read from the cache | This is the token log: one row per model call. The model is chosen per task, on evidence |

If time is short, drop 1b and 4b. Keep 1, 2b, 3, 4 and 5: the decision, the search, a view, the gate and the cost. Step 4 is the one that matters most for the MCP app: it is the only step where a person decides inside the chat.

## If something goes wrong

| What you see | Do this |
|---|---|
| Claude doesn't call the tools | Say "use the delivery-assurance tools" once. If the server isn't listed, go to the fallback |
| "This view is out of date" on a click | Ask "show me draft T72 again" and click once |
| A reply is slow | Keep talking from the "What to say" column. Don't retype the question |
| The draft was already approved | Ask "show me the review queue" and open any draft marked "Checks passed" |
| Claude or the server is down | Use the web app tabs: the release page for steps 1 and 4b, `/ask` for step 2 (tick "include archived"), `/p/DEMO/changes` for step 3, `/review/T72` for step 4, `/quality` for step 5 |

## Extra questions, if someone asks

- What projects do we have, and which releases are blocked?
- What isn't covered in Set B? (A Kanban project, loaded through a mapping file.)
- Why is REQ-059 not covered?
- Show me the readiness of R26.10. (One small card.)
- Which risks in R26.10 could a person accept?
- Draft tests for AC-0092. (Claude writes them on its own usage; the server's checks run on what it sends. Takes about a minute.)
- Run a test for REQ-077. (A mock run that replays a recorded one. A person approves it first, and it never counts as release evidence.)

## What the demo does not show

- Sign-in. The reviewer's name is typed, as in the web app.
- A real test runner. The agent's runs replay recorded runs.
- Drafting from Claude on the other projects. It works on the reference project only.
