# ADR 0012: Sets B (Kanban) and C (Mobile Banking), and undated evidence

- **Status:** Accepted, 2026-12-21 (drafted by Claude from Steve's decisions D1–D11; approved by Steve with the build choices below)
- **Date:** 2026-12-21
- **Decider:** Steve Greco
- **Issue:** W7-03 (Sets B and C)
- **Builds on:** [ADR 0011](0011-adapters-and-set-a.md) (adapters and Set A), [ADR 0009](0009-change-impact-and-stale-tests.md) (stale tests), [ADR 0010](0010-readiness-explanation.md) (readiness)

## Context

Set A showed that one config file can onboard a Jira export. Sets B and C test whether that holds for a Kanban board and for a feature portfolio with JSON stories. Facts that shaped the decisions:

- **Neither source dates its test runs.** Set B's runs carry a build, Set C's tests carry only a last result. The model required `executed_at`, and the latest-run and stale-test rules both compare dates.
- **Set B has no test cases and no scope file.** It has 80 runs, each naming a card and a suite. `release_notes.pdf` §1 says RC-2026.10 includes changes to all four features.
- **Set C links everything to the feature.** Tests, scope and changes name a feature code; only the 40 stories sit below it. `release_scope.xlsx` covers Train-7 only, while a feature and a change name Train-8.
- **Set B's card history disagrees with its board** on the current state of 39 of the 50 cards it covers. `acceptance_and_flow_policy.pdf` §10 says to use current board state.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1 | What a requirement is | **B: every card**, Bug cards included. **C: the feature**, with stories as user stories | C stories as requirements (tests name only the feature, so all 40 would look untested) |
| D2 | B has runs but no tests | **One test per (card, suite)**: 60 tests, 80 runs | One test per run (repeat runs would count as separate tests) |
| D3 | B's release scope | **All 70 cards in RC-2026.10**, whatever their state | Done and Review cards only (hides the open S1 the notes name, on a card in Doing) |
| D4 | C's acceptance hints | **72 DRAFT acceptance criteria** | APPROVED (treats "easy and quick" as agreed) |
| D5 | Undated runs | **`executed_at` may be blank.** Undated runs sort after dated ones | A made-up date (would corrupt the stale-test rule) |
| D6 | An undated PASS under an agreed change | **`STALE_UNDATED`**, a third stale signal: the PASS can't be shown to be current, so it needs review | Nothing (comparing blank dates drops the reason silently) |
| D7 | A release with nothing in scope | **`NO_SCOPE` → REVIEW_REQUIRED** | Leave it (it came out READY with nothing checked) |
| D8 | Value maps | **B:** P0 → release-blocking. **C:** gate "Must Pass" → release-blocking; a test's last result counts toward its feature's train; change decision Review → PROPOSED; Security review → SECURITY_CHANGE, the other two reasons → RULE_CHANGE; stories → READY. All stated assumptions | |
| D9 | B's card history | **Not loaded.** No rule reads it, and the policy prefers the board | A history table with no reader |
| D10 | Adapter | **Extend `tabular`:** JSON files, `explode` (one row per list item), `distinct` (one row per key). No new dependency | One adapter class per set |
| D11 | Left out | PDFs stay unmapped, as in Set A; no project switcher in the app (amended Dec 28, see below) | |

Choices made while building, within these decisions (confirmed by Steve with the ADR):
- **Each undated run is a data-quality WARNING** (`undated_run`). It used to be an ERROR for a run to have no date, so letting blanks through without a word would have weakened the check for the reference project.
- **`STALE_UNDATED` also fires when the change is the undated side.** In Set C both are.
- **`STALE_UNDATED` covers requirement versions too** (added after the PR #57 review, approved by Steve): an undated PASS on a requirement with a dated version needs review, for the same reason as D6. It never replaces `STALE_CHANGE`: an undated change no longer hides a dated one. No current result changes.
- **Set C's lifecycle sets approval:** Committed → APPROVED; Planned → DRAFT and PENDING_REVIEW. No rule reads either column.
- **`distinct` refuses rows that share a key but map to different values,** instead of keeping the first one silently.
- **Exploded rows are numbered through the file's list items,** because `source_row` must be unique. The story's own ID is kept in `source_payload`.
- **A misspelled setting in a config is refused** when it is loaded.

## Consequences

- **Set B, RC-2026.10: BLOCKED.** 1 open S1, 12 open S2, an untested P0 (KB-068), an untested P1 (KB-064), and 16 P0/P1 tests whose latest run was blocked (15) or failed (1). Two of the risks its release notes name fall out of the rules: the open S1 on Notification Reliability (KBUG-007) and the Profile card that is Done with no run (KB-069, a coverage gap).
- **Set C, Train-7: REVIEW_REQUIRED.** Every feature is covered, but 11 tests failed, 11 were not run, and 5 Card Controls passes can't be dated against CR-901. Train-8 is REVIEW_REQUIRED for having no scope.
- **Core changes**, which the issue asks to record:
  - `test_execution.executed_at` is nullable, promotion accepts a blank, and five queries sort undated runs last (Postgres puts NULL first in descending order).
  - Two rules were added: `STALE_UNDATED` in `stale_tests.sql` and `NO_SCOPE` in `no_scope.sql`. Both are general: neither names a project.
  - A bug was fixed in `latest_runs.sql`: a failed run with no environment was described as "no run recorded".
- **Existing results are unchanged.** The readiness reports for the three reference releases and Set A's R24.11 are identical before and after.
- **So the claim to defend is narrower than "no core changes".** Terminology and file formats needed none: they are all in `set_b.toml`, `set_c.toml` and the adapter. Missing evidence did, because the core had assumed every run has a date and every release has a scope.
- **Known gap:** Set C's scope requires "current acceptance criteria + regression + security review". No file supplies a security review and no rule checks for one, so Train-7's reasons don't mention it. The text is kept in `source_payload`.
- **Covered is still weaker than evidenced.** A Set B test exists only because a run exists, so its coverage number counts cards that were ever run, not planned tests.

## Amendment, 2026-12-28 (W8-09): a project switcher

Approved by Steve. It replaces the second half of D11, "no project switcher in the app". The sets and the demo could only be shown from the command line.

- **The project is part of the address.** Releases, coverage, items, traceability and changes live under `/p/{PROJECT}/`, for example `/p/SET_A/releases/R24.11`. The key is checked against the database, and an unknown one is a 404. A link or bookmark always means the same project, which a choice kept only in a cookie can't promise. Old addresses redirect to the reference project and keep their query.
- **Every query on those pages takes the project.** IDs are unique only within a project: `CR-901` is one change in `DEMO` and another in `SET_C`. An item's kind comes from the table it is in, not from its prefix.
- **Two new pages.** Changes shows what `uv run change-impact` prints, from the same function. Projects lists what is loaded and how each source is mapped, read from the adapter's own config file.
- **Drafting, review, Ask and the test agent stay on the reference project.** Their addresses have no project, and a page opened from another project says so. The release pages of other projects offer no drafting steps.
- **Cookies only remember.** The last project and each project's last release are kept to fill in pickers and the sidebar. They never decide which project a page reads.
