# Roadmap

The plan for the capstone: what is done, what is left and in what order, and how the plan changed along the way. The issues themselves are in [ISSUES.md](ISSUES.md), and the agreement on scope is the [statement of work](../sow.md).

The order is deliberate:
1. Understand the domain before writing code.
2. Build the deterministic core (data, traceability, readiness rules) before adding AI.
3. Set up evaluation *at the same time as* the first AI feature, so every later change can be measured.
4. Generalize to Sets A/B/C only after the reference project works.

## Where things stand (Dec 29)

**Done:** Weeks 1–5 (except the two dropped issues), W6-01 change impact and stale tests, W6-02 readiness explanation and risk acceptance, W6-03 model comparison, W7-01 caching, W7-02 adapters and Set A, W7-03 Sets B and C, W8-04 agentic test execution (v1), and the app: W8-01 readiness view, W8-05 review workspace, W8-06 drafting in the app, W8-07 tests in CI, W8-08 the dataset guard, W8-13 the redesign, W8-09 change impact and projects in the app, W8-14 the AI quality page and summary updates, W8-15 approving agent runs in the app, W8-16 live drafting progress, W8-17 a guided view beside the records, W8-18 the app from Claude over MCP, W8-19 answers that lead with the answer, W8-20 a labelled set for the answer judge, W8-22 a faster test suite. Each issue's status and PR is in [ISSUES.md](ISSUES.md).

**In progress:** W8-02 final evaluation. The build pieces, the golden run and the held-out check are done; the defense prep is left.

**In review:** W8-21, the refund scenario in the app, W8-23, conflicts between documents, and W8-24, requirement extraction.

**On the `revised` branch, not going into `main`:** W8-27, one page per release story, W8-28, the source labels, W8-29, one simple app, and W8-30, marking a defect as fixed. W8-29 replaces the story page and most of the labels.

**Next, on `revised`:** a small experiment on real code, planned in [REVISED.md](REVISED.md) as R-01 to R-05 and decided in [ADR 0018](../adr/0018-check-real-code-changes.md).

### Remaining work, in order

| # | Issue | Tier | Why it's here |
|---|---|---|---|
| 1 | W8-02 Final evaluation and defense prep | Human | Closes the original scope |

**Stretch, in order:** W8-10 a risk acceptance end to end, W8-11 the G-027 search miss, W8-12 required evidence in readiness, W8-03 traceability graph view, and v2 of W8-04 on Claude Managed Agents.

**Dropped, then brought back in part (Dec 29):** W4-05 requirement extraction, as W8-24 without the comparison with the CSV ([ADR 0005](../adr/0005-no-requirement-extraction.md)), and W5-05 conflicts between current documents, as W8-23.

### Depth tiers

Each issue is built at one of two depths (the rules are in the repo's `AGENTS.md`):

- **Core:** the decisions a reviewer will question. Design choices are laid out and decided one at a time, and the walkthrough goes deeper.
- **Supporting:** plumbing and presentation. Design choices are approved in one pass, and the build comes in larger pieces.

Work that stays human: the W3-02 labels, ADR decisions and W8-02 defense prep.

## Revision history

- **Nov 5 · Agentic build.** Claude Code writes the code; Steve decides, reviews and explains. W1-02 folded into W2-02, and W1-03 reduced to 3 scenarios.
- **Nov 24 · Scope and depth.** Depth tiers introduced. W4-05 and W5-05 dropped. Reduced: W3-02 to 15 labels, W6-03 to a Claude model and effort comparison, W7-01 to prompt caching, W8-04 to golden scenario G-010. Claude for every LLM part, behind one adapter ([ADR 0003](../adr/0003-llm-provider.md)).
- **Dec 8 · Final-week scope.** W3-04, W7-01, W8-01 and the lessons kept. Sets A, B and C back in scope in full, not on any cut list. W8-03 and W8-04 became stretch. W6-01 and W6-02 cite Doc 07 through retrieval; W6-03 runs the golden runner on Haiku, Sonnet and Opus through the Batches API.
- **Dec 15 · Review workspace.** W8-05 (review pages) and W8-06 (drafting and stale approvals in the app) added, both supporting, because reviewing is a task real users repeat ([review-process.md](../review-process.md)).
- **Dec 17 · Remaining order.** Re-checked against the use case. W8-04 back in scope, after the change-impact, readiness and Sets work. The plan documents were consolidated: one statement of work, status on every issue. The old suggestions list was triaged: S15 and S16 became W8-07 and W8-08, the held-out and injection checks went into W8-02, and the rest were applied or dropped.
- **Dec 22 · Model comparison.** W6-03 starts with Haiku 5.5 for both answers and judging, and moves a task to Sonnet 5.6 or Opus 5.6 only if the evaluation shows it needs one. Token use and cost per useful result are the main output.
- **Dec 28 · Agentic execution.** W8-04 is core and v1 only. The mock runner replays recorded runs, which never count as readiness evidence, and a person approves every run.
- **Dec 28 · Final review.** Re-checked against the use case. Four gaps added to W8-02: the §26 scenario end to end, a first approved AI test, ambiguity in readiness, and a current scorecard with every golden scored.
- **Dec 28 · Additions after the final evaluation.** W8-09 to W8-12 added from the gaps the final evaluation left open. W8-09 comes right after W8-02; the other three are stretch, ahead of W8-03 and W8-04 v2.
- **Dec 28 · App redesign.** W8-13 to W8-16 added for the redesign. W8-13 restyles the existing pages and now comes before W8-09; W8-14, W8-15 and W8-16 follow it. All are supporting tier.
- **Dec 29 · Guided view.** W8-17 added, supporting tier: a second view that leads from one decision to the next. The existing screens stay.
- **Dec 29 · The app inside Claude.** W8-18 added, core tier: an MCP server with views in the chat, beside the web app.
- **Dec 29 · Answers that read as answers.** W8-19 added, supporting tier, after a correct answer proved hard to read and its fact-check proved wrong.
- **Dec 29 · Measuring the answer judge.** W8-20 added, supporting tier: W8-19 fixed the judge but left it without an answer key.
- **Dec 29 · Faster tests.** W8-22 added, supporting tier: the suite had grown to 6 to 10 minutes in CI, most of it one query.
- **Dec 29 · Scope brought back.** W8-21, W8-23 and W8-24 added, supporting tier: the refund scenario runs in the app from start to finish, and two things the brief asks for, requirement extraction and conflict detection, are built in a small form.
- **Dec 29 · AI quality from Claude.** W8-26 added, supporting tier: the models, token use, cost and scores of the AI features can be asked for in the chat.
- **Dec 29 · One page per release story.** W8-27 added, core tier: one page becomes the front door, every statement on it says where it comes from, and a person can record a test result or retire a test.
- **Dec 29 · Source labels everywhere.** W8-28 added, supporting tier: the three labels from W8-27 go on the remaining pages.
- **Dec 29 · One simple app.** W8-29 added, supporting tier: Records, Guided and the release story become one app with five menu items.
- **Dec 29 · Marking a defect as fixed.** W8-30 added, supporting tier, after Steve found no way to accept or close a defect on its own page.
- **Dec 29 · Revised direction.** Decided for the `revised` branch: check real code changes instead of supplied records, starting with an experiment ([REVISED.md](REVISED.md)).

## The original plan

The project started as eight weekly milestones. The themes still describe what each part of the system teaches.

| Week | Dates | Theme | You'll be able to explain… |
|---|---|---|---|
| 1 | Oct 19 – Oct 25 | Orientation & domain | What "delivery assurance" means, and how requirements, ACs, tests, runs and defects relate |
| 2 | Oct 26 – Nov 1 | Delivery model & deterministic core | The normalized model, loading and validation, plus coverage gaps and readiness rules with **no AI** |
| 3 | Nov 2 – Nov 8 | First LLM calls & evaluation harness | Structured outputs, TokenOps logging, golden sets and metrics |
| 4 | Nov 9 – Nov 15 | Document ingestion & retrieval | PDF parsing, chunking, metadata, hybrid search and version-aware retrieval |
| 5 | Nov 16 – Nov 22 | Grounded generation & human review | Generating ACs and tests with citations, blocking unsupported claims, and review gates |
| 6 | Nov 23 – Nov 29 | Change impact, readiness & model comparison | Stale tests, impact propagation, evidence-based go/no-go, and quality/cost/latency trade-offs |
| 7 | Nov 30 – Dec 6 | TokenOps & generalization | Caching, context minimization, tracing, and onboarding Sets A/B/C through adapters |
| 8 | Dec 7 – Dec 13 | Reviewer experience & defense | A readiness view that shows its evidence, plus your final story |
