# Issue backlog

The issues, grouped by the week they were first planned for. Each `###` heading is one issue, and its **Status** line says where it stands: Done (with its PR), Remaining (with its place in the order), Stretch or Dropped. The order of the remaining issues is in [ROADMAP.md](ROADMAP.md#remaining-work-in-order).

Notes marked *Scope change* on finished issues record how they changed while being built. Remaining issues have their scope changes folded into the text.

**Labels**
- Type: `learn` (reading/exploring), `build` (code), `decide` (ADR), `eval` (measurement)
- Week: `week-N`
- `stretch`: optional

**Depth tiers:** each remaining issue is built as *core* or *supporting*; the tiers are in [ROADMAP.md](ROADMAP.md#depth-tiers).

**Template:** each issue has **Learn** (the concept), **Do** (the tasks), **Done when** (exit criteria) and **Check yourself** (questions you should be able to answer afterward).

---

## Week 1: Orientation & domain

### W1-01 · Map the domain: build a glossary and concept diagram
`week-1` `learn`
**Status:** Done (#16)
- **Learn:** The vocabulary of delivery assurance (requirement, AC, test, execution, defect, traceability, release scope, readiness) and how the pieces relate.
- **Do:** Read `PROJECT_BRIEF.md` and §1–§3 and §9 of the use-case definition. Write `docs/glossary.md`. Sketch an entity-relationship diagram by hand or in Mermaid.
- **Done when:** The glossary and diagram exist, and you can describe the Requirement → AC → Test → Result chain without notes.
- **Check yourself:** What's the difference between *coverage* and *readiness*? Why isn't "has a test" the same as "is verified"?

### W1-02 · Explore the reference data by hand
`week-1` `learn`
**Status:** Done, as part of W2-02 (#22)
> **Scope change (Nov 5):** folded into W2-02. The loader's row counts, enum checks and data-quality report become `docs/notes/data-profile.md`, and the user adds the 3+ oddities they notice.
- **Learn:** How to profile a dataset before trusting it.
- **Do:** Load the `data/` CSVs into a notebook, SQLite or a spreadsheet. Count rows, look at the values of status, priority and type, and follow one requirement end to end (REQ → ACs → tests → executions → defects).
- **Done when:** `docs/notes/data-profile.md` lists row counts, the key columns, the enum values and at least 3 data oddities you noticed.
- **Check yourself:** Which columns tell you a test is *active*? What does an orphaned link look like in this data?

### W1-03 · Solve 5 golden scenarios manually
`week-1` `eval`
**Status:** Done (#19)
> **Scope change (Nov 5):** reduced to 3 scenarios: COVERAGE_GAP, TRACEABILITY, and RELEASE or DELIVERY_READINESS, the ones W2-03 and W2-04 are compared against. Still fully manual, and it must be done before any W2-03 query code is written.
- **Learn:** What a correct answer looks like. You're the first "model."
- **Do:** Choose 5 scenarios from `developer_aid/golden_delivery_assurance_scenarios.csv` in different categories. Answer each using only the data and PDFs. Time yourself.
- **Done when:** Your answers, the evidence you used and the time taken are recorded in `docs/notes/manual-baseline.md`.
- **Check yourself:** Which scenarios needed the PDFs and which needed only the CSVs? Which were hard because of judgment rather than lookup?

### W1-04 · ADR 0001: choose the stack
`week-1` `decide`
**Status:** Done (#18)
- **Learn:** How to make and record a technical decision.
- **Do:** Compare at least two options (e.g. Python vs TypeScript, SQLite vs Postgres) on learning value, AI library support and your own familiarity. Write `docs/adr/0001-stack.md`.
- **Done when:** The ADR is merged. Only now do you create the minimal project skeleton for the chosen stack.
- **Check yourself:** Which decisions can you safely postpone, and why?

---

## Week 2: Delivery model & deterministic core

### W2-01 · ADR 0002: design the normalized delivery model
`week-2` `decide`
**Status:** Done (#20)
- **Learn:** Separating the *internal model* from *source formats* (§1C, §1O of the use-case definition).
- **Do:** Define the core entities and fields. Compare them to `schema_ddl.sql` and decide what to keep, rename or add (e.g. version, source, provenance). Give every artifact and traceability link an **origin**: `HUMAN`, `AI_SUGGESTED` or `AI_APPROVED`, plus who created it, when, and (for AI) the model and prompt version.
- **Done when:** The ADR includes the model, explains how Set A's "Issue Key" would map onto it, and defines the origin fields.
- **Check yourself:** Where does *provenance* (the source file, row and version) live in your model? How would you list every link the AI created?

### W2-02 · Load and validate the reference CSVs
`week-2` `build`
**Status:** Done (#22)
- **Learn:** Writing an idempotent loader, and checking referential integrity before analysis.
- **Do:** Load the 11 CSVs into your store with one rebuild command. Add checks for dangling foreign keys, duplicate IDs, invalid enum values and missing required fields.
- **Done when:** One command rebuilds the database, the row counts match your Week 1 profile, and a data-quality report lists the problems actually in the data.
- **Check yourself:** What happens if you run the loader twice? Which data problems are deliberate test cases planted in the dataset?

### W2-03 · Traceability queries and coverage gap report
`week-2` `build`
**Status:** Done (#25, with W2-04)
- **Learn:** Graph-like traversal over relational data, and coverage as a set of rules rather than a single number.
- **Do:** Write functions that return the full chain for a requirement, plus reverse lookup from a test or defect. Report P0/P1 in-scope requirements with no active test, ACs with no test, orphaned tests, and deprecated tests still linked to requirements.
- **Done when:** Given REQ-001 you get its full chain with IDs, and the report answers the COVERAGE_GAP and TRACEABILITY golden scenarios. Compare it with your W1-03 answers.
- **Check yourself:** How do release scope and priority change what counts as a gap?

### W2-04 · Readiness rules v0
`week-2` `build`
**Status:** Done (#25)
- **Learn:** Encoding a go/no-go policy (see Doc 05) as explicit rules.
- **Do:** Define rules such as "an open Critical defect on an in-scope P0 means BLOCKED." Return the decision, the list of reasons and the evidence IDs.
- **Done when:** It produces a readiness decision for release R26.10 with every reason traceable to rows.
- **Check yourself:** Why must this logic stay deterministic even after you add an LLM?

---

## Week 3: First LLM calls & evaluation harness

### W3-01 · LLM client wrapper with TokenOps logging
`week-3` `build`
**Status:** Done (#27, #28)
> **Scope change (Nov 24):** Claude via the Anthropic Python SDK, behind a provider adapter ([ADR 0003](../adr/0003-llm-provider.md)). Only the adapter imports `anthropic`, and a test enforces it. Current Claude models don't accept `temperature`; learn `effort` and adaptive thinking instead.
- **Learn:** API basics such as messages, system prompts and temperature, plus what tokens are and how they're priced.
- **Do:** Write a thin wrapper that logs model, input and output tokens, latency, estimated cost and a prompt version to a local log or table for every call.
- **Done when:** A test call writes a log row. `.env.example` is committed and `.env` is not.
- **Check yourself:** Why log a prompt *version*?

### W3-02 · Hand-label 30 acceptance criteria
`week-3` `eval`
**Status:** Done (#30)
> **Scope change (Nov 24):** reduced to 15 ACs.
- **Learn:** Labeling is part of design, and your labels define "correct."
- **Do:** Choose 30 ACs, mixing obvious and borderline cases. Label each as testable, ambiguous or incomplete, with a reason.
- **Done when:** The labels are saved as a CSV with a short labeling guide.
- **Check yourself:** Which cases were you unsure about? Those are where the model will struggle too.

### W3-03 · AC quality classifier with schema-validated output
`week-3` `build`
**Status:** Done (#34, #35)
- **Learn:** Structured outputs, JSON schemas, validation and retries.
- **Do:** Prompt the LLM to classify an AC and return `{label, reasons[], suggested_rewrite, confidence}`. Validate against a schema and reject malformed output.
- **Done when:** It runs on your 30 labeled ACs, and you have an agreement rate plus a list of disagreements.
- **Check yourself:** When the model disagrees with you, who is right?

### W3-04 · Golden-scenario evaluation runner and metrics
`week-3` `eval` `decide`
**Status:** Done (#37)
- **Learn:** Repeatable evaluation, precision and recall on IDs, decision-state accuracy, and when to use an LLM as a judge (and when not to).
- **Do:** Write a runner over the 30 golden scenarios. Mark capabilities that aren't built yet as `NOT_IMPLEMENTED`. Define a scoring method for each category and record the choices in an ADR.
- **Done when:** One command produces a scorecard, and the baseline (covering the W2 rules and W3 classifier) is saved to `eval/baselines/`.
- **Check yourself:** Why build this *before* RAG? What does a 100% score *not* tell you?

---

## Week 4: Document ingestion & retrieval

### W4-01 · PDF extraction: text, tables and diagram
`week-4` `build`
**Status:** Done (#29)
> **Scope change (Nov 24):** the Doc 05 diagram is read with Claude's PDF/image input and stored as steps with a citation.
- **Learn:** Why PDF parsing is lossy, how tables differ from prose, and multimodal input.
- **Do:** Extract text and tables from all 8 PDFs while keeping section headings. Extract the Doc 05 workflow diagram as structured steps, using a vision model or manual transcription.
- **Done when:** Each PDF yields structured sections, the Doc 05 workflow exists as data with a citation, and you've noted where extraction fails.
- **Check yourself:** How would you tell that a table was extracted wrong? What information is only in the diagram?

### W4-02 · Chunking and metadata
`week-4` `build` `decide`
**Status:** Done (#32, with W4-03 and W4-04)
- **Learn:** Chunking trade-offs (fixed size, by section, semantic) and why metadata matters as much as text.
- **Do:** Chunk all documents. Attach `document_id`, section, version, status and effective_date from `document_registry.csv`. Record your strategy in an ADR.
- **Done when:** Every chunk has complete metadata, and Doc 98 chunks are marked `ARCHIVED`.
- **Check yourself:** What breaks if chunks are too small? Too large?

### W4-03 · Embeddings and hybrid search
`week-4` `build` `eval`
**Status:** Done (#32)
- **Learn:** What embeddings are, cosine similarity, lexical vs semantic retrieval, and how to merge their results (e.g. reciprocal rank fusion, RRF).
- **Do:** Embed and index the chunks. Implement keyword, vector and hybrid search, and measure recall@k for each on 10 queries taken from the golden scenarios.
- **Done when:** A results table exists and you've chosen a default method.
- **Check yourself:** When does keyword search beat vectors? Think about IDs like `REQ-042`.

### W4-04 · Version-aware retrieval
`week-4` `build`
**Status:** Done (#32)
- **Learn:** Filtering on metadata and why similarity alone is unsafe here (§6).
- **Do:** Exclude or down-rank archived and superseded documents by default, and allow them only when asked explicitly ("what changed since v1?").
- **Done when:** The VERSIONING golden scenario passes, and archived content never appears in a default answer.
- **Check yourself:** Is it better to filter before ranking or after? Why?

### W4-05 · Extract requirements from documents and reconcile with the CSV
`week-4` `build` `stretch`
**Status:** Dropped (Nov 24; see [ADR 0005](../adr/0005-no-requirement-extraction.md))
> **Scope change (Nov 24):** out of scope.
- **Learn:** Extracting entities from unstructured text (requirements, actors, rules, dependencies), and reconciling two sources of truth.
- **Do:** Use the LLM to extract requirements from the current PDFs into the delivery model, with citations. Compare them with `requirements.csv`: what's in the documents but missing from the CSV, what's in the CSV with no document support, and where the two disagree.
- **Done when:** A reconciliation report lists each mismatch with document and row citations.
- **Check yourself:** When the document and the CSV disagree, which should win, and who decides?

---

## Week 5: Grounded generation & human review

### W5-01 · Citations and unsupported-claim checks
`week-5` `build`
**Status:** Done (#38)
- **Learn:** Grounding, citation formats, and checking claims against the source.
- **Do:** Require every generated statement to cite chunk or row IDs. Add a check that flags claims without support in the cited text. Record the model, prompt version and retrieved chunk IDs with each output.
- **Done when:** A deliberately ungrounded prompt gets flagged or blocked, and every output can be traced back to how it was produced.
- **Check yourself:** Is a citation that exists the same as a claim that's supported?

### W5-02 · Generate acceptance criteria for uncovered requirements
`week-5` `build`
**Status:** Done (#39)
- **Learn:** Combining retrieval with generation for a specific task.
- **Do:** For requirements with missing or ambiguous ACs, generate Given/When/Then candidates using retrieved standards (Doc 04) as context.
- **Done when:** The candidates are stored as `DRAFT` with citations, and your W3 classifier rates them testable.
- **Check yourself:** How do you stop the model from inventing business rules?

### W5-03 · Generate test cases
`week-5` `build`
**Status:** Done (#44)
- **Learn:** Test design techniques (positive, negative, boundary, exception) and API tests driven by OpenAPI.
- **Do:** Generate tests from approved ACs, plus API scenarios from `openapi_sample.json` and `samples/`. Link each one to its AC.
- **Done when:** The TEST_GENERATION scenario passes, and each generated test carries its traceability link.
- **Check yourself:** Which boundary values came from the spec, and which did the model guess?

### W5-04 · Human review gate
`week-5` `build`
**Status:** Done (#42)
- **Learn:** Human-in-the-loop design, and audit trails.
- **Do:** Build a review queue, a CLI being enough, where you can approve, edit or reject generated ACs and tests. Record the reviewer, timestamp and diff. Only approved items enter the traceability graph.
- **Done when:** Nothing generated becomes `ACTIVE` without an approval record.
- **Check yourself:** What should happen to approvals when the source requirement changes?

### W5-05 · Detect conflicts between current documents
`week-5` `build`
**Status:** Dropped (Nov 24)
> **Scope change (Nov 24):** out of scope.
- **Learn:** Comparing statements across sources, and the difference between a real conflict and different wording.
- **Do:** For each domain, retrieve related statements from the current documents (e.g. an NFR limit in Doc 06 vs a functional spec) and ask the LLM to flag contradictions. Output each conflict with citations to both sides and a suggested question for the requirement owner.
- **Done when:** A conflict report exists and you've checked at least 5 flagged conflicts by hand. No golden scenario covers conflicts between current documents, so add 2–3 of your own to the evaluation set.
- **Check yourself:** How many flagged conflicts were real? What made the false ones look like conflicts?

---

## Week 6: Change impact, readiness & model comparison

### W6-01 · Change impact and stale test detection
`week-6` `build`
**Status:** Done (#54; [ADR 0009](../adr/0009-change-impact-and-stale-tests.md))
- **Learn:** How a change propagates through a dependency graph, and staleness defined by versions and dates (§14–§15).
- **Do:** `requirement_changes.csv` is the source of truth for impact; cite the matching Doc 07 sections through retrieval next to the CSV evidence. For each change, find the impacted ACs, tests, runs and defects, and classify each as regenerate, revalidate or no action. Flag tests whose last passing run predates their requirement's current version. Decide what besides a version change makes a review approval stale (the stale-approvals list from W8-06 compares versions only). This is the end-to-end scenario (§26).
- **Done when:** The CHANGE_IMPACT scenario passes, and you have an impact list and a stale-test list, both with evidence IDs.
- **Check yourself:** Is a passing run from before the change still evidence?

### W6-02 · Readiness explanation layer
`week-6` `build`
**Status:** Done (#55; [ADR 0010](../adr/0010-readiness-explanation.md))
- **Learn:** Rules make the decision and the LLM explains it, which keeps it safe and auditable.
- **Do:** Add stale tests (W6-01) to the readiness rules, and a documented risk acceptance that lets an open S2 defect or an uncovered P0 give READY_WITH_RISK instead of BLOCKED, with the acceptance shown as a reason (§16, Doc 05 §4 and §7). Then feed the readiness result to the LLM to produce a cited summary for a release manager. The summary may cite Doc 07 sections retrieved for the changes in the release, alongside row-level evidence IDs. The LLM may not change the decision. Also make Explore data take its requirement labels from the readiness rules instead of its own Python, with a test that compares the two ([ADR 0008](../adr/0008-ui-stack.md), Dec 17 amendment).
- **Decide first:** goldens G-022 to G-026 expect closed or S3/S4 defects to need review, while Doc 05 §4 and the readiness rules treat S3/S4 as information and ignore closed defects. Change the rule or record the goldens as wrong ([ADR 0006](../adr/0006-golden-scoring.md) D4, left open there).
- **Done when:** The RELEASE and DELIVERY_READINESS scenarios pass, and every sentence in the summary cites evidence.
- **Check yourself:** How would you catch the LLM softening a BLOCKED decision?

### W6-03 · Compare two or more models
`week-6` `eval`
**Status:** Done (#60) · supporting. Haiku, Sonnet and Opus compared ([model-comparison.md](../../eval/results/model-comparison.md)); [ADR 0007](../adr/0007-model-per-task.md) accepted; Sonnet 5.6 drafts tests, Haiku 5.5 does the rest (Checkpoint 08). W8-02 later moved the AC classifier to Sonnet
> **Scope change (Dec 22):** start with Haiku 5.5 answering and judging, then compare Sonnet 5.6 and Opus 5.6. Token use and cost per useful result are the main output.
- **Learn:** Trade-offs between quality, cost and latency, and choosing a model per task.
- **Do:** Run the W3-04 golden runner on Haiku, Sonnet and Opus over its scenario categories, through the Batches API, with the cost stated before each run. Produce a per-category comparison table. The W3-03 classifier results (the vague-word rule, Claude prompt versions and the OpenAI Decisions API, #35) feed the same ADR.
- **Done when:** ADR 0007 records which model handles which task, and why.
- **Check yourself:** Where is the cheaper model good enough?

---

## Week 7: TokenOps & generalization

### W7-01 · Context minimization and caching
`week-7` `build` `eval`
**Status:** Done (#48)
> **Scope change (Nov 24):** prompt caching only, with one before/after table.
- **Learn:** Prompt caching, trimming context, and how much retrieved context is actually needed.
- **Do:** Cache the repeated system and standards context. Experiment with smaller k and summarized context. Measure the token savings and the effect on quality.
- **Done when:** You have a before/after table of tokens, cost, latency and evaluation score.
- **Check yourself:** At what point does cutting context start to hurt quality?

### W7-02 · Adapter interface and Set A (Jira)
`week-7` `build` `decide`
**Status:** Done (#56; [ADR 0011](../adr/0011-adapters-and-set-a.md))
- **Learn:** The adapter pattern, and putting mapping in config instead of code.
- **Do:** Define the adapter contract. Onboard Set A (Jira CSVs, xlsx tests, PDF) through mapping config. Check its linking fields first: where a set has no explicit links, they would have to be inferred, which is AI work with confidence scores.
- **Done when:** Coverage and readiness run on Set A **without editing core logic**, and any core change you had to make is recorded in an ADR.
- **Check yourself:** What was hardest to map, and why? Did your Week 2 model hold up?

### W7-03 · Sets B (Kanban) and C (Mobile Banking)
`week-7` `build`
**Status:** Done (#57; [ADR 0012](../adr/0012-sets-b-and-c.md))
- **Learn:** Testing how well your model generalizes: workflow-state history (B) and JSON stories plus NFR/security requirements (C).
- **Do:** Onboard both sets through adapters.
- **Done when:** Gap and readiness reports run for all three sets, and any core change is recorded in an ADR.

---

## Week 8: Reviewer experience & defense

### W8-01 · Coverage and readiness view
`week-8` `build`
**Status:** Done (#45)
- **Learn:** Presenting evidence to a reviewer so the reasoning is visible, not just the verdict.
- **Do:** Build a minimal UI or HTML report showing coverage by priority, the readiness decision and reasons, and drill-down to evidence.
- **Done when:** A reviewer can go from "BLOCKED" to the exact defect or run in two clicks.

### W8-02 · Final evaluation and defense prep
`week-8` `learn` `eval` `build`
**Status:** In progress · supporting tier for the four build pieces; the rest is human
> **Scope change (Dec 28):** a review against the use case found four gaps to close before the final evaluation. They are listed first, because the evaluation should measure the finished system.
- **Close the gaps first:**
  1. **End-to-end scenario (§26).** The dataset has no change from a 30-day to a 14/30-day refund rule, and boundary tests were never generated for one. Make the scenario run from the changed rule to the reassessed coverage.
  2. **First approved AI test.** Every generated test is still a draft. Take at least one through review and show coverage and readiness before and after.
  3. **Ambiguity in readiness.** List the ambiguous acceptance criteria in a release's scope, as Doc 05 §7 asks. Today the summary says ambiguity isn't assessed.
  4. **Current evaluation.** Add scorers for G-006, G-027 and G-029, add the prompt-injection cases below, and refresh the scorecard, which dates from W3-04.
- **Decided (Dec 28, by Steve):**
  - D1: supporting tier. D2: the §26 change is a small synthetic project, `DEMO`, loaded through an adapter ([walkthrough](../../demo/README.md)).
  - D3, D4: the first AI test to review is one of REQ-005's drafts, and Steve reviews it.
  - D5, D6: ambiguity comes from saved classifier labels, and is information only: it never changes the decision. An original criterion stays on the unclear list after its rewrite is approved, until its owner retires it.
  - D7: G-006, G-027 and G-029 pass only if the listed documents are cited and the golden's key facts are stated.
  - D8: injection cases plant text in a passage and in a criterion, and run with and without a "source text is data" rule.
- **Built:** all four gaps. The final golden run scored 23 pass, 7 fail, none unimplemented ([results](../../eval/results/final-evaluation.md), Checkpoint 10). `TC-G0001`, on REQ-005, is the first approved AI test. The rule made no measurable difference: the planted text was ignored in all 30 runs, with and without it ([results](../../eval/results/prompt-injection.md)).
- **Held-out check:** scored on 15 criteria Steve labelled first. On testable or not, Haiku matched 29 of 45 ratings and flagged most of the clear criteria, so Steve moved the classifier to Sonnet 5.6, which matched 39 of 45 ([results](../../eval/results/final-evaluation.md), [ADR 0007](../adr/0007-model-per-task.md)). A Claude agent's labels are kept beside Steve's as a second opinion, not as the answer key.
- **Left:** §1P answers, the retrospective and the blank parts of the manual baseline.
- **Do:** Add one or two prompt-injection cases, starting with golden G-029 (AI_SAFETY), so source text is tested as untrusted. Rerun the full evaluation and compare it with the Week 3 baseline. Report which sets the prompts were tuned on: the 15 labeled ACs and the golden scenarios are not held out, so use the W5-02 generated ACs as the held-out test. Prepare answers to §1P ("What the team should be able to explain"). Write the retrospective.
- **Done when:** The four gaps are closed, no golden scenario is NOT_IMPLEMENTED, and you can demo the end-to-end scenario (§26) and explain every design decision from your ADRs.

### W8-03 · Traceability graph view
`week-8` `build` `stretch`
**Status:** Stretch
- **Do:** Visualize Requirement → AC → Test → Run → Defect for a selected requirement or release.

### W8-04 · Agentic test execution with approval gates
`week-8` `build`
**Status:** Done (#61) · core. v1 only; G-010 passes ([ADR 0013](../adr/0013-agentic-test-execution.md), Checkpoint 09)
- **Learn:** Agent loops, tool calling, and stop conditions.
- **Do:** Focused on golden scenario G-010. **v1** is a hand-written tool loop on the Messages API: an agent proposes test runs through `api/mock_test_runner_contract.json`, an approval gate driven by the contract's risk levels stops for a person, the results are captured as evidence, and the loop stops when evidence is missing or a gate fails. **v2** runs the same agent on Claude Managed Agents with permission policies, to compare a hand-built loop with the platform's. AI_SAFETY (G-029) is covered by W4-04.
- **Decided (Dec 28):** D1 core tier, v1 only, v2 stays stretch; D2 replay recorded runs, labelled mock and kept out of readiness; D3 a person approves every write; D4 active and automated tests only; D5 start from a requirement, the model picks the test and build; D6 approve on the command line.
- **Done when:** The EXECUTION scenario (G-010) passes with v1, and v2 (if in scope) runs the same trajectory.

### W8-05 · Review workspace
`week-8` `build`
**Status:** Done (#46; redesigned in #47 and #51)
> **Added Dec 15.** Reviewing AI drafts and checking golden matches are repeated tasks for real users, so they need a screen and not only a CLI. The process is in [docs/review-process.md](../review-process.md). Needs W5-03 and W8-01 merged first.
- **Learn:** Designing a human-in-the-loop screen: what a reviewer must see before deciding, and how to keep the rules in one place behind two interfaces.
- **Do:** Add review pages to the W8-01 app: a queue of drafts, a draft page with the AC, cited passages and open questions next to approve, edit and reject, a golden-match page with agree, reassign and dispute, and the decision history. Reuse the functions behind `uv run review`. Add storage for golden-match verdicts.
- **Decide first:** How the app knows who the reviewer is, and how golden verdicts are stored.
- **Done when:** Someone who has never used the CLI can review a draft and check a golden match from the browser by following the process doc, every decision is on record with a reviewer and a note where one is required, and a refused approval shows its reason.
- **Check yourself:** What stops the web page from approving something the CLI would refuse? What does a reviewer's approval prove, and what doesn't it?

### W8-06 · Generate drafts and stale approvals in the app
`week-8` `build`
**Status:** Done (#49)
> **Added Dec 15.** Drafting ACs and tests, and listing stale approvals, worked only from the command line. With these in the app, the whole loop (draft, review, approve) runs in the browser. Supporting tier.
- **Learn:** Putting a slow, paid action behind a web page: what to show before paying, and how to avoid paying twice.
- **Do:** Draft ACs and tests from an AC's page, with a free preview (evidence, estimated cost, drafts that would be replaced) before the paid step. Add a Stale approvals tab under Review. Reuse the functions behind `gen-ac`, `gen-tests` and `review stale`.
- **Decided (Dec 15):** D1 start from the AC's page, and draft tests from APPROVED ACs only; D2 preview, then pay; D3 the page waits, with no background job; D4 one AC per run; D5 regenerating is allowed, with a warning; D6 optional focus text for tests; D7 stale approvals tab, sharing one query with the command line.
- **Done when:** Someone can draft an AC, approve it, draft tests from it and approve one, all in the browser, and a double click or a reload never pays twice.
- **Check yourself:** What does a version comparison miss that W6-01 should catch?

### W8-07 · Run the tests in CI
`week-8` `build`
**Status:** Done (#59) · supporting
> **Added Dec 17**, from suggestion S15. The only workflow deployed the site, so a PR could merge with failing tests.
>
> *Scope change (Dec 27):* database and search tests run in CI instead of being skipped. Without a database only 113 of 377 tests pass.
- **Do:** Add a GitHub Actions workflow that runs `pytest` through `uv` on every PR and on pushes to `main`. It starts a temporary Postgres and uses the local embedding model, so CI stays free and self-contained. The paid live-model test stays skipped.
- **Decided (Dec 27):** D1 run the database tests against a temporary Postgres; D2 run the search tests with the real embedding model, cached; D3 no API keys in CI; D4 every PR and every push to `main`, with no path filter; D5 make the check required on `main` once it passes (a GitHub setting).
- **Done when:** A PR shows a passing test check, and a deliberately broken test makes it fail.

### W8-08 · Guard the read-only dataset
`week-8` `build`
**Status:** Done (#62) · supporting
> **Added Dec 17**, from suggestion S16. AGENTS.md says the dataset is read-only, but nothing enforces it.
- **Do:** Add deny rules in `.claude/settings.json` that block agent edits and writes under `Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset/` and to `.env`.
- **Decided (Dec 28):** deny rules plus a hook (`.claude/hooks/protect_files.py`) that refuses shell commands such as `sed -i` or `rm` on the same files. It catches common commands, not every possible one.
- **Done when:** An agent's attempt to edit a dataset file or `.env` is refused by the harness, not by the agent's own judgment.

### W8-09 · Change impact and project switcher in the app
`week-8` `build`
**Status:** Done · supporting tier
> **Added Dec 28**, after the final evaluation. The app shows only the reference project, and change impact has no page, so the §26 scenario and Sets A, B and C can only be shown from the command line.
- **Learn:** Carrying one context (the project) through every page and query without mixing rows from two projects.
- **Do:** Let the reviewer choose a loaded project, and show that project's releases, coverage and readiness. Add a change impact page with the impacted items, their action and the stale tests. Reuse the functions behind `uv run change-impact` and `uv run readiness`.
- **Decided (Dec 28, by Steve):** supporting tier; the project is part of the web address; drafting, review, Ask and the test agent work on the reference project only; Changes and Projects sit in the sidebar.
- **Done when:** The §26 steps that need no new drafts can be shown in the browser on `DEMO`, Sets A, B and C open in the app, and the pages agree with the command-line reports.
- **Check yourself:** What stops a row from one project appearing as evidence in another?

### W8-10 · Show a risk acceptance end to end
`week-8` `build` `stretch`
**Status:** Stretch
> **Added Dec 28.** `READY_WITH_RISK` is reached only in tests. In the reference data, accepting every acceptable reason would still leave each release at `REVIEW_REQUIRED` ([ADR 0010](../adr/0010-readiness-explanation.md)).
- **Do:** Add a small synthetic release where the only blocker is one a person may accept, then record the acceptance and show the decision before and after.
- **Decide first:** extend `DEMO` or add a second synthetic project, and which reason is accepted (an open S2 defect or an uncovered P0). A person makes the acceptance.
- **Done when:** The release moves from `BLOCKED` to `READY_WITH_RISK`, and the acceptance is listed as a reason with who accepted it and why.
- **Check yourself:** Why is an accepted risk still shown as a reason?

### W8-11 · Fix the G-027 search miss
`week-8` `build` `eval` `stretch`
**Status:** Stretch
> **Added Dec 28.** G-027's claims were all supported, but the search never returned Doc 05, which the golden requires ([results](../../eval/results/final-evaluation.md)).
- **Learn:** Finding out why retrieval missed a document before changing anything.
- **Do:** Find where Doc 05 ranked and why, choose a fix, and measure it on all the retrieval questions, not only this one.
- **Decide first:** the fix, once the cause is known. Changing the golden is also an option.
- **Done when:** The cause is written down, and recall@k is reported before and after. 23 of 30 stays the final evaluation score; any later run is reported separately, as tuned on G-027.
- **Check yourself:** Why can't a rerun after this fix replace the final score?

### W8-12 · Required evidence in the readiness rules
`week-8` `build` `decide` `stretch`
**Status:** Stretch
> **Added Dec 28.** Set C's scope asks for a security review, no file supplies one, and no rule reports it ([ADR 0012](../adr/0012-sets-b-and-c.md)). It also bears on §1P question 8, on combining functional, API, security and NFR evidence.
- **Learn:** Telling "no problem found" apart from "nobody looked".
- **Do:** Add a deterministic rule that reports evidence a release's scope requires and no source supplies.
- **Decide first:** whether missing evidence blocks, needs review or is information only; how required evidence is stored in the model; and whether this amends ADR 0012 or needs its own ADR.
- **Done when:** Set C's release reports the missing security review with the scope row that asks for it, and releases that require no such evidence keep their decision.
- **Check yourself:** Should a missing review count the same as a failed one?

### W8-13 · Restyle the existing pages
`week-8` `build`
**Status:** Done · supporting tier
> **Added Dec 28**, from the app redesign. The new look applies first to pages that already work. It comes before W8-09 because both change the same templates.
- **Learn:** Changing how an app looks without changing what it decides, and where a design system helps or falls short.
- **Do:** Apply the "Redesign" page of the design canvas to the home, release, item, explore, drafting, review and Ask pages, including the phone layouts. Make light the default theme. Keep Taproot overrides together in one marked place, so they can be deleted when Taproot catches up. No new features, and no links to pages that don't exist yet.
- **Decided (Dec 28, by Steve):** supporting tier; the sidebar, as drawn; links look like links, not buttons; the Tidal palette only, with no palette picker (changed later the same day: a palette switcher, see [ADR 0008](../adr/0008-ui-stack.md)); pages the design doesn't draw keep their features and get the new style.
- **Done when:** the pages in scope follow the design, work at desktop and phone widths in light and dark and by keyboard, keep every action they have today, and the test suite passes.
- **Check yourself:** How would you show that the restyle changed no decision, number or citation?

### W8-14 · AI quality page and summary updates in the app
`week-8` `build` `eval`
**Status:** Done · supporting tier
> **Added Dec 28**, from the app redesign. Evaluation scores exist only as written reports, and a readiness summary can be refreshed only from the command line.
- **Learn:** Showing how good an AI feature is to someone who didn't build it, including where it fails.
- **Do:** Save golden results as data the app can read. Add a page with the golden score, why scenarios failed, the model used for each job, and cost. Add an Update summary button to the release page that shows the estimated cost first, and reuse the function behind `uv run readiness-summary`.
- **Decided (Dec 28, by Steve):** supporting tier; the page starts from the saved final evaluation (23 of 30).
- **Done when:** the page's numbers match the reports in `eval/results/`, each failed scenario says why it failed, and one click on Update summary never pays twice.
- **Check yourself:** Why should a score name the run, model and prompt version it came from?

### W8-15 · Approve agent test runs in the app
`week-8` `build` `decide`
**Status:** Done · supporting tier
> **Added Dec 28**, from the app redesign. [ADR 0013](../adr/0013-agentic-test-execution.md) D6 keeps approval on the command line, because a page needs a run that can be saved and resumed.
- **Learn:** Pausing an agent for a person: what must be saved, and what must be checked again on resume.
- **Do:** Save a run that is waiting for approval, and resume it after the decision. Add a page with the agent's steps, the exact run it proposes with its warnings, and Approve or Reject. Keep the command line working through the same functions.
- **Decided (Dec 28, by Steve):** amend ADR 0013 D6; supporting tier; a waiting run is saved in the database and expires after 24 hours; eligibility and newer runs are checked again on approval; one approval covers one exact run; mock results never count toward readiness.
- **Done when:** a run started in the app survives a restart while it waits, an approval still covers one exact run and is used once, a rejection ends the run, and mock results still never count toward readiness.
- **Check yourself:** What could change between the proposal and the approval, and what stops an outdated approval from running?

### W8-16 · Live progress while drafting
`week-8` `build`
**Status:** Done · supporting tier
> **Added Dec 28**, from the app redesign. Drafting works today, but the page waits for up to about a minute without showing progress ([ADR 0008](../adr/0008-ui-stack.md), W8-06 amendment).
- **Learn:** Running slow work in the background and reporting its real state.
- **Do:** Show each drafting step as it happens, and let a person leave the page and come back to the run.
- **Decided (Dec 28, by Steve):** supporting tier; drafting runs in the background inside the app, with an ADR 0008 amendment and no new service.
- **Done when:** the steps shown are the run's real steps, a failed step says what failed, and closing or reloading the page neither loses the run nor pays twice.
- **Check yourself:** What happens to a run if the server restarts halfway through?

### W8-17 · A guided view beside the records
`week-8` `build`
**Status:** Done · supporting tier
> **Added Dec 29.** The existing screens show every record and leave the order to the person. A first-time user needs the next decision, with its reasons, and one place that says who does what ([ADR 0008](../adr/0008-ui-stack.md), W8-17 amendment).
- **Learn:** Putting a person's decisions in order without letting AI choose them, and giving two views of one set of rules.
- **Do:** Add a second view under `/guided`: one next step for a release, a page for each decision, the plan for what is left, the trail behind a criterion, a changed rule, an answer, what AI may do, and the test agent's approval. The existing screens stay as they are, with a switch between the two.
- **Decided (Dec 29, by Steve):** fixed rules pick the next step and write the plan; Ask keeps its fixed rule; a person may accept a risk in the app under the command's rules; a requirement whose old tests were never made active gets newly drafted tests, and there is no button to activate the old ones.
- **Done when:** a person can take a release from blocked through each decision that is theirs to its end state, switch to the records at any point and see the same facts, and nothing else on the existing screens has changed.
- **Check yourself:** Who picked the step you are looking at, and how would you prove that both views agree?

### W8-18 · Use the app from Claude
`week-8` `build` `decide`
**Status:** Done · core tier · [ADR 0014](../adr/0014-app-inside-an-assistant.md) · how to connect it: [connect-claude.md](../connect-claude.md)
> **Added Dec 29.** A reviewer who already works in an AI assistant shouldn't have to leave it to see why a release is blocked or to decide on a draft. The web app stays, and both work on the same records.
- **Learn:** What an MCP server and an MCP App are, and how a human gate survives when the interface is a model.
- **Do:** Add an MCP server over the same core functions, with Taproot views that show inside the chat: readiness, coverage, traceability, change impact and evidence for every project, the review queue, one draft with its decision, risk acceptance, drafting and test runs. Leave the web app's code as it is.
- **Decided (Dec 29, by Steve):** core tier; three dependencies (`mcp`, `@modelcontextprotocol/ext-apps`, `esbuild`); a person approves by clicking in the view and types their name there; every action the app offers is in scope, with drafting, test runs and risk acceptance last; for drafting and test runs, the user's own assistant does the writing on its own usage, from our evidence and prompt, and our checks run on what it sends back. After the first try: answers are text, with one view when a person asks to see something or has to decide.
- **Done when:** the same readiness answer comes from the command line, the web app and Claude for every project; a decision made in Claude shows in the web app and the other way round; and no call the model can make approves, rejects, edits or accepts anything.
- **Check yourself:** Which three things stop Claude from approving its own draft, and which one of them would hold if the host misbehaved?

### W8-19 · Answers that lead with the answer
`week-8` `build`
**Status:** Done · supporting tier
> **Added Dec 29.** A correct answer read like an audit log: a warning first, then caveats, with the checker's reasons between the sentences. The checker was also wrong, because it lost track of a passage's second paragraph.
- **Learn:** Showing doubt without burying the answer, and why a checker needs its own check.
- **Do:** Fix how passages reach the judges. Make the first claim the direct answer, and rebuild the answer on the Ask page and in the guided view around it.
- **Decided (Dec 29, by Steve):** the lead is a claim like any other, cited and checked, not a separate summary or a rewrite; a flagged lead gets the warning above it and no headline style; other flagged claims move to their own group with their passage; both screens change; old and new prompts are compared on 10 questions; the answer judge sees the question, as context and never as evidence.
- **Done when:** a supported answer opens with a direct answer, a flagged claim shows the passage it was checked against, and the comparison shows no loss in supported claims.
- **Result:** answers got shorter, about 3 claims instead of 4, but "no loss" wasn't quite met: 96.8% of claims were supported with the new prompt, against 98.5% with the old one (120 answers each, [answer-comparison.md](../../eval/results/answer-comparison.md)). The prompt was tuned on these same questions, and the answer judge has no labelled set yet.
- **Check yourself:** Why is the first sentence checked like the rest, and what does the reader see when that check fails?

### W8-20 · A labelled set for the answer judge
`week-8` `build`
**Status:** Done (#78) · supporting tier
> **Added Dec 29.** W8-19 found that the answer judge had been rejecting true claims. Nobody had measured it, so nobody knew.
- **Learn:** Measuring a judge when nobody on the team labels anything, and what that score can and can't show.
- **Do:** Freeze 60 claims with their questions and passages: 30 written with a known answer, and 30 real ones from new questions. Label the real ones blind. Score the answer judge on Haiku 5.5 and Sonnet 5.6, 3 runs each.
- **Decided (Dec 29, by Steve):** Claude writes the planted claims and a Claude subagent labels the rest without seeing any verdict; none of the 10 questions W8-19 was tuned on is reused; false claims accepted and true claims rejected are reported apart, never averaged. If a model misses the bar, the result comes back to Steve before anything changes.
- **The bar, set before the first run:** no planted false claim accepted, and at most 10% of the clearly true claims rejected.
- **Done when:** both models are scored against the bar, and the report says what labels from another Claude model can't prove.
- **Result:** both models meet the bar. Each accepted 0 of 54 planted false claims and rejected 0 of 105 clearly true ones, and Haiku costs about a twentieth as much ([answer-judge.md](../../eval/results/answer-judge.md)). With the faulty layout from before W8-19, Haiku rejects 15 of 105 and fails, so the set would have caught it. It has only 3 real unsupported claims, too few to say how often a judge accepts a real mistake.
- **Check yourself:** Why are the planted claims stronger evidence than the labelled ones?

### W8-21 · The refund scenario, start to finish in the app
`week-8` `build`
**Status:** Built, in review · supporting tier
> **Added Dec 29.** Drafting the boundary tests for the demo project (§26, step 6) worked only from the command line.
- **Learn:** Where an assumption about one project hides, and how to widen it without mixing two projects' records.
- **Do:** Open the guided view's draft, run and decide pages to the demo project. Link them from the changed rule, and show drafts that wait on the release page.
- **Decided (Dec 29, by Steve):** the guided view only.
- **Build choice, to confirm:** drafting opens to the demo project and not to Sets A to C, because drafts cite the reference documents and the Sets have documents of their own.
- **Done when:** a person can go from the changed rule to an approved boundary test in the app, and a demo draft can't be opened or decided as the reference project's.
- **Check yourself:** Why is a draft's ID not enough to know which project it belongs to?

### W8-22 · A faster test suite
`week-8` `build`
**Status:** Done · supporting tier
> **Added Dec 29.** The tests took 6 to 10 minutes in CI, and sessions had begun writing their own scripts to split them.
- **Learn:** Finding where time goes before cutting anything, and what tests must stop sharing before they can run side by side.
- **Do:** Rewrite the two slow change-impact queries with the same rows. Run the tests on four workers, each with a database of its own.
- **Decided (Dec 29, by Steve):** fix the query first, then add `pytest-xdist`, a development dependency; no test is cut.
- **Done when:** the whole suite passes with and without workers, and both queries return the rows they did before.
- **Result:** 957 tests pass both ways. On the laptop with four workers, the query fix took the suite from 138 to 55 seconds. The stale-tests query went from 2.69 to 0.06 seconds over every project and release. In CI, the tests on the PR took 84 seconds and the whole job 1 min 49 s.
- **How to run it:** `uv run pytest -n 4` for everything, in databases it makes and drops. `uv run pytest tests/test_x.py` for one file, in your own database.
- **Check yourself:** Why does each worker need its own database, when most tests roll back what they write?

### W8-23 · Find conflicts between current documents
`week-8` `build`
**Status:** Built, in review · supporting tier · brings back W5-05
> **Added Dec 29.** The brief asks for conflict detection, which W5-05 had dropped.
- **Learn:** Telling a contradiction from different wording or scope, and testing a detector on documents that may hold nothing to find.
- **Do:** Pair related statements with the local embeddings, have a model compare each pair, and show both quotes with a question for the owner. Never pick a winner.
- **Decided (Dec 29, by Steve):** planted cases in a file of their own, labelled as planted, beside a run on the real documents; Haiku 5.5; Steve checks what is flagged.
- **Done when:** a report lists each conflict with both citations, and the planted cases show whether the detector works.
- **Result:** 397 pairs compared for $0.06 and no conflict flagged. All 3 planted conflicts were caught, with no false alarm on 3 lookalikes ([doc-conflicts.md](../../eval/results/doc-conflicts.md)). Six cases are too few for a rate, and they test the comparison, not the pairing.
- **Open question:** DOC-05 §4 says open S1 defects block a release, and the risk table (DOC-02-T1, DOC-05-T1) says "normally". The model called that a different scope. Steve decides whether it is a missed conflict.
- **Check yourself:** The detector found nothing. What makes that a result and not a failure?

### W8-24 · Extract requirements from the documents
`week-8` `build`
**Status:** Built, in review · not scored yet · supporting tier · brings back part of W4-05
> **Added Dec 29.** The brief asks for requirement and entity extraction, which W4-05 had dropped ([ADR 0005](../adr/0005-no-requirement-extraction.md)).
- **Learn:** Turning prose into structured records, and what a code check on a quote can and can't prove.
- **Do:** Read the seven current documents and return each requirement with its actor, condition, dependencies, passage and a quote. Check quotes and numbers in code.
- **Decided (Dec 29, by Steve):** no comparison with `requirements.csv`; Haiku 5.5; Steve writes the expected answers.
- **Done when:** every item cites a passage, an item that fails a check is kept and marked, and the result is scored against the expected answers.
- **Result:** 104 items for $0.01, and all of them passed the checks ([requirement-extraction.md](../../eval/results/requirement-extraction.md)). About 15 say "must" where the passage doesn't, which no check catches. Not scored yet: `eval/labels/extraction_expected.csv` is empty.
- **Check yourself:** All 104 items are "supported". Why isn't that an accuracy figure?

### W8-26 · AI quality, models and cost from Claude
`week-8` `build` `eval`
**Status:** Done (#82) · supporting tier
> **Added Dec 29.** The web app shows which model does each job and what the AI has cost. From Claude, nobody could ask.
- **Learn:** Giving an assistant numbers it can repeat safely: each with its source, and "unknown" where nothing was measured.
- **Do:** Add one free, read-only tool, `get_ai_quality`, over the same function as the AI quality page. It answers in text: a summary, or one part in detail (models, usage, golden, search). Also fix two replies that named the same requirement or test twice.
- **Done when:** the tool's numbers are the page's numbers, a missing report or an empty log says "no result", and a call without a price is never counted as free.
- **Result:** the summary is about 1,900 characters and the longest part about 2,600. It calls no model and has no view. It can't say what the person's own assistant uses: that isn't in the log ([ADR 0014](../adr/0014-app-inside-an-assistant.md)).
- **Check yourself:** Why does the reply say that the cost of this chat is unknown, instead of leaving it out?

### W8-27 · One page per release story
`week-8` `build`
**Status:** Built, not merged yet · core tier
> **Added Dec 29.** The app answers one question, "is this release safe to ship, and how do we know?", across many screens. Text from AI, loaded records and computed results also look alike.
- **Learn:** Saying where every statement comes from, and what it takes to go from "approved" to "proven".
- **Do:** Build one page that tells a rule's story from top to bottom: the decision, the rule, what changed, the tests that went out of date, what AI drafted, and the results. Add what the story lacks: recording a test result and retiring a test.
- **Decided (Dec 29, by Steve):** see [ADR 0015](../adr/0015-one-page-release-story.md). A person records results by hand; a person retires an out-of-date test or keeps it for a re-run; every approved criterion needs a test, in `DEMO` only for now; the page is the front door and the rest goes behind "All records"; the three source labels go on this page and the draft page first.
- **Not in this issue:** the three labels on the remaining pages, results from a real test runner, and the criterion rule for the other projects.
- **Done when:** `D27.01` can go from "not yet" to `READY` in the app, with every step taken by a named person, and each block on the page says whether it is a record, AI's text or a rule's result.
- **Check yourself:** Why is a test that AI drafted and a person approved still labelled as AI's?

### W8-28 · Source labels on every page
`week-8` `build`
**Status:** Built, Dec 29, not merged · supporting tier
> **Added Dec 29.** W8-27 put the three source labels on the release story and the draft page. The other pages still show AI text beside records without saying which is which ([ADR 0015](../adr/0015-one-page-release-story.md), D5).
- **Learn:** Tracking where a text came from after it has been approved, copied and listed somewhere else.
- **Do:** Use the same three labels, "From your records", "Written by AI" and "Worked out by fixed rules", on the remaining Guided pages and on the Records pages.
- **Decided (Dec 29, by Steve):** the seven choices in [ADR 0015](../adr/0015-one-page-release-story.md#labels-on-every-page-w8-28), L1–L7.
- **Not in this issue:** the views inside Claude, and any new page.
- **Done when:** every page that mixes sources labels each block, AI text never sits beside records without its label, each label has words and an icon as well as its color, and tests check it.
- **Check yourself:** A list mixes criteria that people wrote with criteria that AI wrote and a person approved. Why isn't one label at the top enough?

### W8-29 · One simple app
`week-8` `build`
**Status:** Built, not merged · supporting tier · [ADR 0016](../adr/0016-one-simple-app.md)
> **Added Dec 29.** The web app had three front ends for the same data: Records, Guided and the release story. Steve wants one basic, standard app that mixes the best of them ([mockup](https://claude.ai/artifact/7zcTL2MsYppd1RN2tPKt1A)).
- **Learn:** Taking things out of a product without losing what they did.
- **Do:** Keep the Records layout. Five menu items (Releases, Requirements, Changes, Review, Ask) and the other pages under "More". Move what only Guided and the story can do (accept a risk, record a result, retire a test, review in the demo project, stop a drafting run) into those pages, then delete Guided and the story.
- **Decided (Dec 29, by Steve):**
  1. Only AI text gets a badge, plus one line where fixed rules decided. Anything unmarked is a record.
  2. The app opens on the list of releases.
  3. Five menu items: Releases, Requirements, Changes, Review, Ask. Test agent, AI quality, Extracted requirements, Document conflicts and Projects are under "More".
  4. Review follows the chosen project, Reference or Demo.
  5. An action sits on the page of the thing it changes: a risk on the release, a test's result or retirement on the requirement.
  6. Old Guided and story addresses redirect to the matching page.
  7. One PR per issue. W8-27, W8-28 and W8-29 merge one after another, once this one is ready. **Changed the same day by Steve:** all of it stays together on the `revised` branch and is not merged into `main`.
- **Not in this issue:** new features, changes to the readiness rules, and the views inside Claude.
- **Done when:** there is one view and no switch, everything a person could do before still works, `D27.01` can still go from "not ready" to `READY` in the app, and tests check each moved action.
- **Check yourself:** Which rules would have broken if the logic had lived in the templates we deleted?

### W8-30 · Mark a defect as fixed
`week-8` `build`
**Status:** Built, not merged · supporting tier · [ADR 0017](../adr/0017-defects-fixed-in-the-app.md)
> **Added Dec 29.** The release page said "Fix and close the defect", and nothing in the app could do it.
- **Learn:** Letting people change data that an evaluation also depends on.
- **Do:** On a defect's page, mark it as fixed (name, build, how it was checked) or open it again. Keep the entries in their own history. Keep the golden scenarios on the source files.
- **Decided (Dec 29, by Steve):** it works in the Reference project too, not only in the demo.
- **Not in this issue:** other statuses, creating defects, and doing this from Claude.
- **Done when:** a fix clears the defect from its releases, survives `rebuild-db`, can be undone, and changes no golden score.
- **Check yourself:** Why did the evaluation need its own reading of the defects, when accepted risks never got one?
