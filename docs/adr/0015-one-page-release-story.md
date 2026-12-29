# ADR 0015: One page per release story

- **Status:** Draft. D1–D5 are Steve's decisions, 2026-12-29. B1–B7 are choices Claude made while building and wait for Steve's approval. Drafted by Claude
- **Date:** 2026-12-29
- **Decider:** Steve Greco
- **Issue:** W8-27 (one page per release story)
- **Builds on:** [ADR 0008](0008-ui-stack.md) (the web app, no sign-in), [ADR 0009](0009-change-impact-and-stale-tests.md) (stale tests), [ADR 0010](0010-readiness-explanation.md) (readiness), [ADR 0013](0013-agentic-test-execution.md) (mock runs never count)

## Context

The app answers one question: is this release safe to ship, and how do we know? The answer was spread over many screens, and a loaded record, a sentence from AI and a rule's result looked much the same.

Three things were also missing, so no release could reach `READY` in the app:

- **No way to record a result.** An approved test stayed "not run" for ever.
- **No way to retire a test.** A test that checks the old rule kept holding the release back.
- **Coverage is per requirement.** One active test was enough, however many criteria the requirement has.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1 | Where a new test result comes from | A person records pass, fail or blocked, with their name, the build, the day and a note on the evidence. It is labelled as recorded by hand | Importing a results file; a small refund service to really test |
| D2 | What happens to an out-of-date test | A person retires it, or keeps it for a re-run, with a reason. Its history stays | Retiring it automatically when the rule changes |
| D3 | Whether every criterion needs a test | Yes, in `DEMO` only for now, so no other project's decision changes | Everywhere; keeping one test per requirement |
| D4 | What happens to the other screens | The story page is the front door. The rest is behind "All records" | Replacing the guided view completely |
| D5 | Where the source labels go first | The story page and the draft page. The other pages follow in their own issue | All templates at once |

Choices made while building:

| # | Choice | Why |
|---|---|---|
| B1 | Results and retirements are one append-only table, `test_log`, that `rebuild-db` never drops. Each entry is copied into the core tables, as approvals are | Every existing query, the readiness rules included, sees them without a second path |
| B2 | They can be recorded in `DEMO` only | The reference project's numbers are the answer key for the evaluation |
| B3 | An untested criterion needs review. It doesn't block | Doc 05 only makes an untested requirement block. This rule is ours, and it still keeps the release from `READY` |
| B4 | A criterion can be `SUPERSEDED`, and `AC-901` in the demo data now is | It says "30 days for every customer", which `AC-902` and `AC-903` replaced. As an approved criterion it would need a test that contradicts the new rule |
| B5 | "Keep" after "retire" makes the test active again | A mistake can be put right, and both entries stay on record |
| B6 | A result keeps the day the test ran, never a later one | A run from before the change, recorded today, must still count as out of date |
| B7 | A test that AI drafted keeps its AI label after approval | Approval says who accepted it, not who wrote it |

## Consequences

- `D27.01` can go from `REVIEW_REQUIRED` to `READY` in the app. Between the two it can be `BLOCKED`: with both old tests retired and no new one approved, the requirement has no test at all.
- **A result by hand is a claim.** The app has no sign-in and runs nothing, so it can only say who recorded what. The label says so.
- **One test per criterion doesn't prove both sides of a limit.** `AC-902` has two edges, day 14 and day 15, and one test satisfies the rule. The person approving still has to look.
- Core schema: a run may come from `test_log` instead of a source file, `test_case` gains `RETIRED` and `acceptance_criterion` gains `SUPERSEDED`. **An existing database needs `uv run rebuild-db` once.** Reviews, accepted risks and drafts survive it.
