# ADR 0021: Test runs, small bugs and the verdict rules

- **Status:** Draft, 2026-12-30. Steve made decisions D1 to D6 before the build. The choices B1 to B5 and this text are waiting for his approval. Drafted by Claude
- **Date:** 2026-12-30
- **Decider:** Steve Greco
- **Issue:** R-03 ([REVISED.md](../plan/REVISED.md))
- **Builds on:** [ADR 0018](0018-check-real-code-changes.md) (container, small bugs, verdicts) and [ADR 0020](0020-changes-and-answers.md) (the practice changes)

## Context

A verdict needs proof: test results that belong to the exact code being judged, and a sign that those tests can fail. R-03 builds this without AI, so that R-04 can add AI evidence to rules that already work.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1 | What identifies a version | A SHA-256 fingerprint of every file's path and content. Each result carries one for the code, one for the tests, and the ID of the container image | The base commit plus a hash of the patch, or a Git commit for each version |
| D2 | The container | A new one for each run: no network, no secrets, read-only copies, 30 seconds, 256 MB, 64 processes, 1 CPU | One container for each change, or one that stays up |
| D3 | What a run can report | A crash is a failure. A timeout, a missing or skipped test, or an unreadable report means the run didn't finish | A crash as no answer, or pytest's exit code only |
| D4 | The small bugs | Four edits: move the edge of a comparison, reverse it, move a whole number by one, remove a check. They go into the whole service **after** the change | Only the changed lines, or the service before the change |
| D5 | When tests are good enough | Each promise at risk has a test that noticed a small bug, **and** some test notices every small bug on a changed line | The first half only, as first planned, or every small bug anywhere |
| D6 | The baseline | Two results, reported separately: tests only (method 1 of the experiment), and the full rules with all five promises at risk (a check that the parts work together) | Only one of them |

**D5 changes a rule in the plan.** The first half alone was too weak: on the original service, the tests for every promise already notice at least 8 small bugs, including promises with known gaps. On the practice changes it would have called both missed bugs `READY`. The change rests only on the practice changes, before anything was scored.

**D4 makes one rule more exact.** A timeout on a copy with a small bug counts as "not noticed". It leads to `CAN'T TELL` only if that leaves a promise or a changed line without proof.

## Choices made while building

| # | Choice | Why |
|---|---|---|
| B1 | Each existing test has a `@pytest.mark.promise("P1")` label. A small pytest plugin in the image copies it into the report | The link between a test and its promise stays next to the test |
| B2 | A result for other code, tests or image is treated as missing, not dropped | Dropping it could hide an unnoticed small bug and lead to `READY` |
| B3 | If the tests don't finish on the service **before** the change, the checker stops with an error | That is a problem with the setup, not with the change |
| B4 | A change that touches files outside the service stops with an error | Nothing here would test those files, so any verdict would be misleading |
| B5 | Six containers run at the same time | The six practice changes, with 198 small bugs, take about 30 seconds |

## Results on the practice changes

From [r-03.txt](../../experiment/practice/results/r-03.txt).

| | Bugs caught | Bugs called `READY` | False alarms | Good changes called `READY` | `CAN'T TELL` |
|---|---|---|---|---|---|
| Tests only | 1 of 3 | 2 of 3 | 0 of 3 | 3 of 3 | 0 |
| Full rules | 1 of 3 | 0 of 3 | 0 of 3 | 1 of 3 | 2 bugs, 2 good changes |

The small bugs stopped both wrong `READY` answers but caught no more bugs. That needs better tests, which is R-04's job.

## Consequences

- `CAN'T TELL` will be more common. The bar allows 4 of 20, so R-04's tests have to close gaps on the changed lines.
- An edit that doesn't change behavior can't be noticed by any test. On a changed line, it would keep a good change at `CAN'T TELL`.
- A deleted line leaves nothing to break, so only the first half of D5 covers it.
- The edits don't expose the gap in P4: none of them makes the service pay twice while every test still passes. Claude knew this from `GAPS.md` and Steve left the edits alone, because adding one would tune the checker to the answers.
- A test runs in the same process as pytest, so one written to deceive could fake its report. The checks catch accidents only.
- A container shares its kernel with Docker's Linux machine. That is enough for tests from our own model, but not for code from strangers.
- The tests of this project now need Docker for more than the database.
- `experiment/practice/results/` shows the right answers, so R-04 has to keep it out of every prompt.
