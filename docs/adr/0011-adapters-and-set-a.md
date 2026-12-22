# ADR 0011: Source adapters, canonical staging and Set A (Jira)

- **Status:** Accepted, 2026-12-21 (drafted by Claude from Steve's decisions D1–D6 on 2026-12-18; approved by Steve with the build choices below)
- **Date:** 2026-12-18
- **Decider:** Steve Greco
- **Issue:** W7-02 (adapter interface and Set A)
- **Builds on:** [ADR 0002](0002-delivery-model.md) (the delivery model), W2-02 (staging, checks and promotion)

## Context

Until W7-02 the loader knew only the 11 reference CSVs. The SOW asks for Sets A, B and C to run "through adapters and config without editing core logic", and W7-02 is the first of them. Facts that shaped the decisions:

- **The pipeline was already in two halves.** Staging held source rows as text; checks and promotion read staging by the reference column names; everything after promotion (readiness, coverage, the app) reads only core tables, already filtered by project key.
- **The model already had projects.** Every core row has a `project_id` and IDs are unique per project. Two places assumed one project: `run_checks` took the run as `max(id)`, and both sets need the same staging table names.
- **`rebuild-db` drops every core table** on each run, so a second project loaded the same way would wipe the first.
- **Set A** is a Jira export: 5 Epics, 45 Stories and 10 Bugs in one CSV; `implements` (Story→Epic) and `blocks` (Bug→Story) links that never disagree with `Parent`; 45 tests in an xlsx, each naming its Story, with 5 Stories (COM-146…150) untested; release scope and P0/P1 criticality set per Epic. It has no test runs, no ACs, and Bugs have a priority but no severity.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1 | Where an adapter hands off | **Canonical staging.** An adapter fills `staging.<table>` with the reference CSV columns; the existing checks and promotion run unchanged. The reference loader is the identity adapter | Domain objects and a new loader (rewrites promotion and checks); writing straight to core (skips the checks and `dq_issue`) |
| D2 | Loads with two projects | **Rebuild everything, one project after another**, in one transaction: each adapter stages, then checks and promotion run for its run and project. Checks and promotion take the run explicitly | Per-project reload (new deletion code across about 13 tables); a database or schema per project |
| D3 | What a requirement is in Set A | **The Story.** The Epic is kept as `epic_id` | The Epic (coverage rolls up and hides the 5 untested Stories); both (nested requirements, double counting) |
| D4 | Value maps | (a) `priority` from the Story's Jira priority, Highest→P0, High→P1, Medium→P2; `release_blocking` = YES when the Epic's criticality is P0. (b) Bug priority as severity, Highest→S1, High→S2, Medium→S3, **a stated assumption**: priority is urgency, severity is impact. (c) Bug To Do→OPEN, In Progress→IN_PROGRESS, Done→FIXED (not CLOSED); Story `status` and `approval_status` set to APPROVED, the Jira status kept in `source_payload` | (a) Epic criticality only, or Story priority only. (b) Every Bug S2; leaving severity unset (drops the defects from readiness) |
| D5 | Config format and xlsx | **TOML** (standard library, comments allowed); **openpyxl** to read xlsx, used only inside the adapter | YAML (new dependency, implicit typing such as `NO` → false); JSON (no comments); a Python dict. pandas; parsing the xlsx XML by hand |
| D6 | Missing evidence, and where Set A shows | (a) Readiness rules unchanged: each in-scope P0/P1 test with no run gives `LATEST_RUN_NOT_RUN`. `rebuild-db` lists the canonical tables the source does not supply, so "not supplied" is never read as "rejected". (b) `--project` on `readiness` and `coverage-report`; the web app stays on REFERENCE | (a) A project-level "no execution evidence" rule; skipping the run rule. (b) A project switcher in the app (fits better after Sets B and C) |

Choices made while building, within these decisions (confirmed by Steve with the ADR):
- **One generic adapter, not a Jira one.** Everything Jira-specific fits in `set_a.toml`: row filters, many-to-one joins, column renames, constants, templates and value maps. No hooks in code were needed. The adapter is `tabular` (CSV and xlsx); Set A is its first config.
- **Epic scope reaches Stories by a join.** `release_scope` rows come from the Story rows, joined to the Epic's scope row. A Story whose Epic is out of scope has no scope row.
- **Trace links come from the tests.** Coverage reads `trace_link`, and Set A states the link on the test (`Linked Story`), so each test gives one VERIFIES link with the ID `TL-<test>` and no AC.
- **A staging row keeps the file and line of the row it came from**, and `source_row` must be unique within a staging table (data-quality issues find rows by table and row). The contract refuses duplicates, and a join that matches more than one row.
- **Extra columns are allowed in staging.** Promotion ignores them, but they land in `source_payload`: Set A keeps `jira_status`, `epic_id` and the Epic's `criticality` there. The model's `release_scope.criticality` column (commented "Set A only") therefore stays NULL: filling it would mean editing `promote.py`, which D1 rules out. Readiness reads only `release_blocking`, which D4a derives from criticality.
- **Staging schemas.** Each project loads in `staging`, which is then renamed `staging_<key>`. REFERENCE loads first and its schema goes back to `staging` at the end, so its row IDs, and the tests that read `staging`, are unchanged.
- **Approved AI rows** are restored after each project's promotion. Both statements skip rows already in core, so REFERENCE's approvals keep the IDs they had.
- `feature_requirements.pdf` and `api_contract.json` are reported as files no mapping reads. They aren't mapped in this issue.
- **The config is checked when it is loaded** (added after the PR #56 review). Unknown tables, files and target columns are refused, and so is an `extra` name that would shadow a canonical or bookkeeping column. A typo fails at load rather than loading blanks.
- **Edge cases the PR #56 review found, fixed before Sets B and C need them:** a blank row inside a sheet is skipped without renumbering the rows below it (provenance); an empty sheet has no rows; a template can read a joined column (`{scope.Release}`); a blank join key matches nothing, as in SQL.

## Consequences

- The reference project is unchanged: every core row, IDs included, plus its data-quality issues and the readiness result for each release, matched a snapshot taken before the change. A test now checks this on every run.
- Set A loads with no data-quality issues: 45 requirements, 45 tests and links, 10 defects. R24.11 is **BLOCKED**: 4 open S1 and 3 open S2 Bugs, `UNCOVERED_P0` COM-148, `UNCOVERED_RELEASE_BLOCKING` COM-146 and COM-147, plus REVIEW_REQUIRED for COM-149 and 30 tests with no run. COM-150 (P2, not blocking) is a coverage gap but not a readiness reason.
- **Core changes**, which the issue asks to record: `run_checks` and `promote` take the run and project instead of reading the latest run; `reference_emptied` is scoped to the project; `print_counts` and the data-quality report are per project; `rebuild` loops over adapters. No readiness, coverage or traceability logic changed.
- **Queries that assumed one project.** The PR #56 review found lookups by external ID or release with no project filter. One broke: G-007's scorer picked Set A's R24.11, so `golden-eval` errored. The golden scorers now name REFERENCE for every lookup, and the item page's related-records queries find the record within its project. Other unscoped lookups by external ID would surface when Sets B and C bring colliding IDs; a test now covers the two fixed.
- The Week 2 model held for Set A with no schema change. Where it did not fit directly, the mapping absorbed it (Story as requirement, Epic scope through a join, links from tests) or an assumption is stated (D4b).
- With no ACs, Set A's AC coverage reads 0 gaps: the AC report counts existing ACs, so it can't show a gap for ACs that were never written. The load report's "not supplied" line is where that absence shows.
- Rebuilding Set A also rebuilds REFERENCE (a few seconds). A failure in any adapter rolls back the whole rebuild and leaves the old database as it was.
- Sets B and C (W7-03) add a config each, plus any adapter code their formats need (B's state history, C's JSON stories). Done in [ADR 0012](0012-sets-b-and-c.md): B's history was left out.
