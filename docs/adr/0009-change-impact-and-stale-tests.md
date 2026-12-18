# ADR 0009: Change impact and stale tests

- **Status:** Accepted, 2026-12-17 (drafted by Claude from Steve's decisions; Steve approved it with the four build choices)
- **Date:** 2026-12-17
- **Decider:** Steve Greco
- **Issue:** W6-01 (change impact and stale test detection)
- **Builds on:** [ADR 0001](0001-stack.md) (decision logic in SQL), [ADR 0004](0004-chunking-and-retrieval.md) (retrieval), [ADR 0006](0006-golden-scoring.md) (golden scoring)

## Context

The use case asks the system to find what a requirement change affects (§3.5, §14) and to tell a historical PASS apart from current coverage (§15). The end-to-end scenario (§26) is a changed refund rule. Six facts about the data shaped the decisions:

- **Doc 07 and the CSV disagree.** Doc 07's impact table (DOC-07-T1) names CR-011, CR-019, CR-027 and CR-034. Only CR-027 describes the same change in both. Doc 07's CR-011 is a new mandatory checkout field; the CSV's is an API change on a payments requirement (REQ-036).
- **No version history.** A requirement has only its current `version` and `effective_date`. A change row carries no version.
- **G-004 has no CSV change.** It asks about a mandatory field on checkout submit. None of the CSV's four API changes is on a checkout requirement, and the golden lists no requirement IDs.
- **Endpoints don't link to requirements.** `api_endpoints.csv` has only a `domain`.
- **Size.** 45 changes (19 APPROVED, 10 IMPLEMENTING, 16 PROPOSED). In the CSVs, their requirements have 103 ACs, 46 tests and 29 defects, and 11 requirements have more than one change.
- **Doc 07's guidance is per change type.** API (§2), business rule (§3) and non-functional (§4) changes each have a section. Security and scope changes don't.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1 | Doc 07 vs the CSV | The CSV is the source of truth. Each Doc 07 table row is compared with the CSV, and a mismatch is reported as a data conflict (3 of 4) | Ignore Doc 07's table; trust Doc 07 for those IDs |
| D2 | Citing Doc 07 | Retrieval over Doc 07's prose, with the change type and description as the query. A test checks that API, rule and NFR changes land on §2, §3 and §4. Security and scope changes cite §1 and §5, labelled general | A fixed type → section table with no retrieval |
| D3 | Which changes count | All 45. PROPOSED changes are a forecast: listed, but they never make a test stale | Approved and implementing only; all treated alike |
| D4 | What makes a test stale | Two reasons: `STALE_VERSION` (last PASS older than the requirement's effective date) and `STALE_CHANGE` (last PASS older than the latest approved or implementing change). A PASS from any release counts, with its release in the evidence | Either signal alone |
| D5 | The action for each item | A fixed table, change type × item type → `REGENERATE`, `REVALIDATE`, `NEW_TEST_REQUIRED` or `NO_ACTION`, each cell traced to Doc 07. Runs get no action of their own; closed defects get `NO_ACTION` | The issue's three labels only; LLM labelling |
| D6 | How far impact spreads | Direct links, plus domain widening where Doc 07 asks: endpoints and other same-domain tests for API changes, endpoints for security changes. Widened items are `POSSIBLE` | Direct only; widening for every change |
| D7 | Stale review approvals | An approval is also stale when an approved or implementing change on its requirement was requested on or after the approval day. Flagged, never revoked | Revoke automatically; versions only |
| D8 | How G-004 passes | A G-004 scorer runs a what-if API change on the checkout domain through the same impact query. G-028 is scored from the `STALE_CHANGE` reasons | An LLM parses the question; leave G-004 unimplemented |

Choices made while building, within these decisions (Steve confirmed them on 2026-12-17):
- `NEW_TEST_REQUIRED` sits on the requirement row, since the missing test doesn't exist yet.
- Widened (`POSSIBLE`) items get `REVALIDATE`.
- A PASS on the same day as the effective date or change request counts as current (dates are compared, not times).
- Citations search Doc 07's prose only. Its table outranked §4 for NFR changes and names changes that conflict with the CSV.

## Consequences

- `uv run change-impact` writes the impact list and the stale-test list with evidence IDs. The full report is `eval/results/change-impact.md`: 28 `NEW_TEST_REQUIRED`, 94 `REGENERATE`, 275 `REVALIDATE`, 42 `NO_ACTION`, and 53 stale tests (42 `STALE_VERSION`, 13 `STALE_CHANGE`, 2 with both).
- G-004 and G-028 pass with document recall 1.00 and no LLM cost. A free golden run gives PASS 11, FAIL 5, SKIPPED 8, NOT_IMPLEMENTED 6 (was 8).
- Everything is SQL and retrieval: reproducible and free. The labels are only as good as the action table, and a reviewer can read it in one place (`sql/impact/impacted_items.sql`).
- The D7 signal flags nothing on today's data: every real approval (December) postdates every change request in the dataset (September–October). It works when a change arrives after an approval, which the test shows.
- Seventeen requirements take effect after the last recorded run (Oct 16), so every passing test on them is `STALE_VERSION` by definition.
- W6-02 adds the stale tests to the readiness rules. This issue only reports them.
