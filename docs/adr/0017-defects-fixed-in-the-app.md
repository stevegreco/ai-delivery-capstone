# ADR 0017: Marking a defect as fixed in the app

- **Status:** Proposed. Steve made decisions D1 and D2 on 2026-12-29, before the build. This text and the build choices B1–B4 are Claude's and wait for approval
- **Date:** 2026-12-29
- **Decider:** Steve Greco
- **Issue:** W8-30 (mark a defect as fixed)
- **Builds on:** [ADR 0015](0015-one-page-release-story.md) (results recorded by hand), [ADR 0016](0016-one-simple-app.md) (actions sit on the page of the thing they change)

## Context

A defect's status came only from the source files. The release page said "Fix and close the defect" and gave no way to do it, so an open S1 blocked its release for ever.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1 | What a person can do on a defect's page | Mark it as fixed, with their name, the build and how they checked. Open it again later. Accept the risk of an S2 there too | Only a link to the release page |
| D2 | Where it works | The Reference project and the demo. The evaluation is kept apart from these changes | The demo only, as for test results (ADR 0015, B2) |

Choices made while building:

| # | Choice | Why |
|---|---|---|
| B1 | An append-only table, `defect_log`, that `rebuild-db` never drops. The latest entry sets the defect's status | The same pattern as `test_log`: every rule and page reads one status, and the source file never changes |
| B2 | "Open it again" only undoes a fix made here, and gives back the status in the source file | Reopening a defect that the source closed would contradict the source |
| B3 | A golden run reads each defect as its source file has it, inside its own transaction | The scenarios' answers come from the source files. A click must not change a score |
| B4 | A critical (S1) defect can be marked as fixed, though nobody can accept it as a risk | Fixing it is the one way to clear it |

## Consequences

- An S1 no longer blocks a release for ever, and a decision in the Reference project can now change by hand.
- **A fix by hand is a claim.** The app has no sign-in and checks no build. The defect's page says who claimed it and that the app didn't check.
- **Not kept apart:** accepted risks and approved AI tests in the Reference project still reach the evaluation, as before.
- While golden scenarios run after someone marked a defect as fixed, `model-eval` runs them one at a time, and a change to that same defect waits for the scenario.
