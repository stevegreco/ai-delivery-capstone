# ADR 0020: The changes, their answers and how they are proven

- **Status:** Accepted by Steve, 2026-12-30: D1 to D4 before the build, B1 to B3 (choices Claude made while building) and this text after it. Drafted by Claude
- **Date:** 2026-12-30
- **Decider:** Steve Greco
- **Issue:** R-02 ([REVISED.md](../plan/REVISED.md))
- **Builds on:** [ADR 0018](0018-check-real-code-changes.md) (who makes the changes) and [ADR 0019](0019-refund-service.md) (the service, its promises and its test gaps)

## Context

The experiment scores three ways of checking a change, so it needs an answer key. A wrong answer in the key would count a correct checker as wrong. An answer that leaks would make the score worthless.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1 | How a change is stored | Two folders. `changes/<id>/` has the patch and its description, `answers/<id>/` has the answer and the hidden test | One folder per change, or a git branch per change |
| D2 | Size and realism | Small pull requests of roughly 5 to 40 lines, each with a believable purpose. Bugs and good changes look alike | Edits of 1 to 5 lines, or 40 to 120 lines |
| D3 | How the bugs are spread | Every gap gets one or two of the six missed bugs. All five promises appear among the caught candidates | More bugs on the hard promises, or no rule |
| D4 | What proves a good change | It passes the existing tests, a hidden test of its own, and the hidden tests of every other change in its set | Its own hidden test only, or one shared test file |

For a bug, the hidden test has to pass before the change and fail after it because a check failed. A crash proves nothing. A patch may touch only the service, never the tests or what the `refunds` package exports.

## Choices made while building

| # | Choice | Why |
|---|---|---|
| B1 | The six practice changes are 1 caught, 2 missed and 3 good | Close to the 4, 6 and 10 of the real set |
| B2 | Claude picked the 20, because Steve asked it to. It drew them at random, once, with a fixed seed, within the rules in D3 | Claude wrote the changes. A random draw keeps its preferences out of the pick |
| B3 | The proof script runs several changes at the same time, each on its own copy | The practice set takes about 2 seconds instead of 4 |

## Consequences

- The plan and ADR 0018 say that Steve picks the 20. He passed that on, so no person has checked that the changes are realistic or that nothing gives an answer away. The proof covers only the answers.
- Claude wrote the changes, the answers and the hidden tests. A Claude model will also be scored on them, and may find bugs of this kind easier than a person would.
- The 20 are on a branch of their own, which must not be merged into `revised` or opened by whoever builds the assistant until the scoring.
- The session that wrote the changes can't build the assistant.
