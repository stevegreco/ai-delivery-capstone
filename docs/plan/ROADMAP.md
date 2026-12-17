# Roadmap: 8 weeks (Oct 19 – Dec 13, 2026)

Weeks run Monday to Sunday. Week 6 includes US Thanksgiving (Nov 26).

Each week maps to a GitHub **milestone**, and each week's issues are in [ISSUES.md](ISSUES.md).

The order is deliberate:
1. Understand the domain before writing code.
2. Build the deterministic core (data, traceability, readiness rules) before adding AI.
3. Set up evaluation *at the same time as* the first AI feature, so every later change can be measured.
4. Generalize to Sets A/B/C only after the reference project works.

Eight weeks is tight, so most weeks combine two themes. The plan assumes **8–10 focused hours a week**. Understanding the core matters more than finishing everything, so scope is reviewed at checkpoints and trimmed early rather than late.

## Plan revisions

### Nov 5: agentic build
The build became agentic (see [AGENTS.md](../../AGENTS.md)): Claude Code writes the code, and Steve decides, reviews and explains. The deterministic core was sequenced first: W1-04 stack ADR → W1-03 manual baseline (3 scenarios) → W2-01 delivery model ADR → W2-02 loader and validation → W2-03 → W2-04.

### Nov 24: scope and depth
Scope is focused on the end-to-end scenario (use-case §26): deterministic core → LLM calls with logging → retrieval → grounded generation → review gate → change impact → readiness explanation → evidence view → agentic test execution.

**Depth tiers** (see [AGENTS.md](../../AGENTS.md)). Each remaining issue is built at one of two depths:

| Tier | Issues | How it's built |
|---|---|---|
| **Core**: the decisions a reviewer will question | W2-03, W2-04, W3-04, W5-01, W5-04, W6-01, W6-02, W7-02, W8-04 (v1) | Small pieces, each checked before the next |
| **Supporting**: plumbing and presentation | W3-01, W3-03, W4-01, W4-02, W4-03, W4-04, W5-02, W5-03, W6-03, W7-01, W7-03, W8-01, W8-03, W8-04 (v2) | Larger pieces, design choices approved together, then a lesson walkthrough |

Human work: W3-02 labels, journals, ADR decisions, W8-02 defense prep.

**Out of scope:**
- W4-05 Requirement extraction and reconciliation
- W5-05 Conflicts between current documents

**Reduced:**
- W3-02: 15 labeled ACs.
- W4-01: the Doc 05 diagram is read with Claude's image input.
- W6-03: model and effort-level comparison on a subset of scenario categories.
- W7-01: prompt caching with one before/after table.
- W8-04: golden scenario G-010 only.

**Provider:** Claude for every LLM part, isolated behind one adapter (ADR 0003).

**Remaining schedule**

| Dates | Issues | Lesson |
|---|---|---|
| Nov 24 – Nov 30 | W2-03, W2-04, W3-01, W3-04 | 01 Deterministic core, 02 LLM calls and evaluation |
| Dec 1 – Dec 6 | W3-02, W3-03, W4-01–04, W5-01, W5-02 | 03 Retrieval, 04 Grounded generation (part 1) |
| Dec 7 – Dec 13 | W5-03, W5-04, W6-01, W6-02, W6-03, W7-01, W8-01, W8-03, W8-04, W8-02 | 04 (part 2), 05 Change impact and readiness, 06 Agents |

If time runs short, drop in this order: W8-04 v2, W8-03, W7-01.

### Dec 8: final week scope
The evaluation runner, prompt caching, the reviewer view and all six lessons stay in scope. The two agent and graph issues become stretch goals.

**In scope:** W3-04, W5-01 to W5-04, W6-01 to W6-03, W7-01, W7-02, W7-03, W8-01, W8-02, and lessons 04, 05 and 06.

**Sets A, B and C are back in scope (Dec 8).** W7-02 (adapter contract and Set A) and W7-03 (Sets B and C) are full issues again, not stretch and not coverage-only. Gap and readiness reports must run on all three sets without editing core logic. They are not on the drop list.

**Stretch:** W8-03 and W8-04 (v1 and v2). W8-04 v1 moves from the core tier to stretch.

**Week 6 details:**
- W6-01 and W6-02 cite Doc 07 sections through retrieval, next to the CSV evidence.
- W6-03 compares Haiku, Sonnet and Opus by running the W3-04 runner over its scenario categories, using the Batches API with the cost stated before each run. The W3-03 classifier comparison (rule, Claude prompt versions, and a second provider) feeds the same ADR.

**Schedule**

| Dates | Issues | Lesson |
|---|---|---|
| Dec 8 – Dec 9 | W5-01, W6-01, W3-04 (independent of each other) | 04 Grounded generation (part 1) |
| Dec 10 | W5-02 → W5-04 → W5-03 | 04 (part 2) |
| Dec 11 | W6-02, W6-03, ADR on model per task | 05 Change impact and readiness |
| Dec 12 | W7-01, W8-01, W7-02 | 06 Agents (W8-04 concepts) |
| Dec 13 | W7-03, W8-02; then stretch: W8-04 v1, W8-03, W8-04 v2 | |

### Dec 15: review workspace
W8-05 (review workspace) is added and in scope, in the **supporting** tier. Reviewing AI output is a step users repeat, so it gets a documented process ([review-process.md](../review-process.md)) and a screen. It builds on the W8-01 app and comes after W8-01 and before W8-02, so the final evaluation and demo can use it.

W8-06 (generate drafts and stale approvals in the app) is added after it, also **supporting**, and comes before W6-01. W6-01 then decides what else makes an approval stale.

### Dec 17: agentic test execution back in scope
W8-04 moves from stretch into scope. It is the only planned way to record new run results, and readiness can't change without them: every release is BLOCKED or REVIEW_REQUIRED on defects, coverage and runs that come from the read-only dataset. W8-03 stays stretch.

**Decide first** (at the start of W8-04):
- The depth tier, and whether v2 (Managed Agents) is in scope or stays stretch.
- How the mock runner picks an outcome, and whether its runs count as readiness evidence or are labelled apart from real runs.
- Which rule wins when the contract says a run needs no confirmation and the issue says a person approves every run.
- Whether waivers and risk acceptance (Doc 05 §4, §7) come with it. Without them, open S2 defects keep every release BLOCKED even when every run passes.

**Order for the remaining work.** Re-reviewed against the use case (§26, §27, §1N, §1P). §24 calls agentic validation optional, so it comes after the work the end-to-end scenario and the defense questions depend on:

| # | Issue | Why it's here |
|---|---|---|
| 1 | W6-01 Change impact and stale tests | The end-to-end scenario (§26) is the first project acceptance item. Stale tests are a readiness input (§3.6) |
| 2 | W6-02 Readiness explanation | Answers §17 with evidence. Add risk acceptance and a READY_WITH_RISK state (§16, Doc 05 §4), so a release can reach a defensible non-blocked state |
| 3 | W7-02 Set A (Jira) adapter | §1N Stage 2; defense questions 10 and 13 |
| 4 | W7-03 Sets B and C | §1N Stages 3–4; defense questions 11–13 |
| 5 | W6-03 Model comparison and ADR 0007 | §21 |
| 6 | W8-04 Agentic test execution | §24, optional. In scope, but after the work above |
| 7 | W8-02 Final evaluation and defense prep | Closes the project |

W8-03 stays stretch.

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

## Week by week

### Week 1 (Oct 19 – Oct 25): Orientation & domain
Read the spec closely, explore the data by hand, and work through 5 golden scenarios **yourself**. Your manual answers are the first baseline every later version is compared to. Choose your stack and write your first ADR.

### Week 2 (Oct 26 – Nov 1): Delivery model & deterministic core
Design the common internal model. Load and validate the reference CSVs. Then answer the hard questions with plain queries: which P0/P1 requirements have no active test, which tests are orphaned, and whether the release is blocked. This is the part an LLM must *not* replace.

### Week 3 (Nov 2 – Nov 8): First LLM calls & evaluation harness
Wrap an LLM client that logs model, tokens, latency and cost from the first call onward. Build an AC ambiguity classifier with validated structured output, and compare it against labels you write by hand. Turn the golden scenarios into a repeatable evaluation run and record the baseline.

### Week 4 (Nov 9 – Nov 15): Document ingestion & retrieval
Parse the 8 PDFs, including tables and the Doc 05 diagram. Chunk them with full metadata. Compare keyword, vector and hybrid search, and make retrieval version-aware so archived Doc 98 never wins over current guidance. Stretch: extract requirements from the PDFs and reconcile them with the CSV.

### Week 5 (Nov 16 – Nov 22): Grounded generation & human review
Generate candidate ACs and test cases grounded in retrieved context, with citations. Add an unsupported-claim check and a review queue where nothing is published until you approve it. Detect conflicts between current documents.

### Week 6 (Nov 23 – Nov 29): Change impact, readiness & model comparison
Trace requirement changes to the ACs, tests and evidence they affect, and flag stale tests. The rules make the readiness decision and the LLM explains it. Run the evaluation against two or more models.

### Week 7 (Nov 30 – Dec 6): TokenOps & generalization
Add caching and context minimization, and measure the savings. Onboard Sets A, B and C through adapters and mapping config only.

### Week 8 (Dec 7 – Dec 13): Reviewer experience & defense
Build a minimal coverage/readiness view where a reviewer can drill down from any decision to the evidence behind it. Rerun the full evaluation, compare it with the Week 3 baseline, and prepare the final walkthrough.

## Each week
- Start: read that week's issues, decide the order, and pick what to cut if time runs short.
- During: one issue per branch and PR, even working solo. The PR description is a learning artifact.
- End: write `docs/journal/week-NN.md` and update the evaluation baseline if something changed.
