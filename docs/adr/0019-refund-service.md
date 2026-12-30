# ADR 0019: The refund service, its promises and its test gaps

- **Status:** Accepted by Steve, 2026-12-30: D1 to D3 before the build, B1 to B4 (choices Claude made while building) and this text after it. Drafted by Claude
- **Date:** 2026-12-30
- **Decider:** Steve Greco
- **Issue:** R-01 ([REVISED.md](../plan/REVISED.md))
- **Builds on:** [ADR 0018](0018-check-real-code-changes.md), which set the five promises and chose plain Python

## Context

The experiment plants bugs in a small service and measures who finds them. That needs three things: promises that can be read only one way, a way to run the same tests before and after a change, and known gaps in the existing tests.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1a | How days are counted | Calendar dates in UTC, with delivery as day 0. The request date counts, not the approval date | 24-hour blocks from the delivery time |
| D1b | What counts toward the total | Paid refunds and refunds waiting for approval | Paid refunds only, with another check at approval |
| D1c | What makes two requests the same | An ID from the caller. The same ID with different details is refused | The same order and amount |
| D1d | The $500 limit | Per request. $500.00 is paid at once | Per order |
| D2 | The service's shape | One object that keeps everything in memory, a clock passed in, and money in whole cents | Plain functions, or an object that saves to SQLite |
| D3 | The test gaps | Four promises have a gap and P2 is fully tested ([GAPS.md](../../experiment/GAPS.md)) | One or two promises with no tests, or a gap in all five |

## Choices made while building

Claude made these, and Steve approved them.

| # | Choice | Why |
|---|---|---|
| B1 | A repeated request gets its **first** result, even after an approval. It still says `WAITING` once the refund is paid | It follows D1c as written |
| B2 | A call that makes no sense raises an error, such as an unknown order or a negative amount | `REFUSED` then always means that a rule said no |
| B3 | A request made before delivery is accepted, and PROMISES.md says nothing promises otherwise | None of the promises covers it |
| B4 | Three gaps that nobody planned were closed with tests | They weren't in D3 |

## Consequences

- Tests use only what `refunds` exports. A change can rewrite the code behind it, and the hidden tests still run.
- Someone can avoid approval by splitting a refund. That is a known limit, not a planted bug.
- A manager can't reject a refund, so a waiting refund holds its part of the total for good.
- The service saves nothing, so the experiment says nothing about bugs that involve a database.
- The session that built the service knows the gaps. The assistant must not, so R-04's test for leaked answers has to cover `experiment/GAPS.md` and the lesson in `learn/`.
