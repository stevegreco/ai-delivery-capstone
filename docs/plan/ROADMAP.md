# Roadmap

The plan for the capstone: what is done, what is left and in what order, and how the plan changed along the way. The issues themselves are in [ISSUES.md](ISSUES.md), and the agreement on scope is the [statement of work](../sow.md).

The order is deliberate:
1. Understand the domain before writing code.
2. Build the deterministic core (data, traceability, readiness rules) before adding AI.
3. Set up evaluation *at the same time as* the first AI feature, so every later change can be measured.
4. Generalize to Sets A/B/C only after the reference project works.

## Where things stand (Dec 22)

**Done:** Weeks 1–5 (except the two dropped issues), W6-01 change impact and stale tests, W6-02 readiness explanation and risk acceptance, W7-01 caching, W7-02 adapters and Set A, W7-03 Sets B and C, and the app: W8-01 readiness view, W8-05 review workspace, W8-06 drafting in the app. Each issue's status and PR is in [ISSUES.md](ISSUES.md).

**In progress:** W6-03 model comparison. Three models compared and [ADR 0007](../adr/0007-model-per-task.md) accepted. Built, with Checkpoint 08; not merged yet.

### Remaining work, in order

Ordered against the use case (§26, §27, §1N, §1P). §24 calls agentic validation optional, so it comes after the work the end-to-end scenario and the defense questions depend on.

| # | Issue | Tier | Why it's here |
|---|---|---|---|
| 1 | W6-03 Model comparison and ADR 0007 | Supporting | §21 |
| 2 | W8-04 Agentic test execution | Decide first | §24, optional, but in scope |
| 3 | W8-02 Final evaluation and defense prep | Human | Closes the project |

**Small, do alongside:** W8-07 tests in CI (built, in review) and W8-08 a guardrail for the read-only dataset. Both are supporting and can land at any point.

**Stretch:** W8-03 traceability graph view.

**Dropped:** W4-05 requirement extraction ([ADR 0005](../adr/0005-no-requirement-extraction.md)) and W5-05 conflicts between current documents.

### Decide first for W8-04

- The depth tier, and whether v2 (Managed Agents) is in scope or stays stretch.
- How the mock runner picks an outcome, and whether its runs count as readiness evidence or are labelled apart from real runs.
- Which rule wins when the contract says a run needs no confirmation and the issue says a person approves every run.
- Whether the risk acceptance added in W6-02 covers what W8-04 needs. Without it, open S2 defects keep every release BLOCKED even when every run passes.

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
