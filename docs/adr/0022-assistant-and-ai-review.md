# ADR 0022: The assistant and the one-prompt AI review

- **Status:** Accepted by Steve, 2026-12-30: D1 to D6 before the build, D7 during it, B1 to B5 (choices Claude made while building) and this text after it. Drafted by Claude
- **Date:** 2026-12-30
- **Decider:** Steve Greco
- **Issue:** R-04 ([REVISED.md](../plan/REVISED.md))
- **Builds on:** [ADR 0018](0018-check-real-code-changes.md) (the experiment and its bar), [ADR 0021](0021-test-runs-and-rules.md) (the rules) and [ADR 0003](0003-llm-provider.md) (one model adapter)

## Context

R-03's rules let no bug through on the practice changes, but caught only what the existing tests catch. The assistant adds tests written by AI. It has to beat a much simpler method: showing the change to the model once and asking whether it is safe.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1 | What the AI sees | Everything a reviewer would have: the promises, the service before the change, the existing tests, the description and the patch. The same for both methods | Leave out the description, or write tests without seeing the change |
| D2 | The model calls | Two: name the promises at risk, then write tests for them | One call for both, or one call per promise |
| D3 | A second try | One. The model hears which tests failed on the old code and which small bugs went unnoticed, and never that a test failed on the changed code | No retry, or a retry only for tests that fail on the old code |
| D4 | How much AI tests count | The same as existing tests, after three entry checks: the test names a promise at risk, uses only what the service exports, and passes on the old code | They can't block a change alone, or only they can prove a promise |
| D5 | What the AI review answers | The same three verdicts, with a reason and the promise it thinks is broken | Only `READY` or `NOT READY`, or a risk score |
| D6 | Tuning | At most three rounds on Haiku 5.5, each with six changes three times, then freeze. Stop early if at least two of three repeats catch both missed bugs, call no bug `READY` and raise no false alarm | One round, or until all six are right |
| D7 | A change that adds something new | Keep the rule: a test of a new method fails on the old code and is thrown out, so the change can end as `CAN'T TELL` | Let such tests show that small bugs are noticed, or ignore small bugs in new methods |

## Choices made while building

| # | Choice | Why |
|---|---|---|
| B1 | Each AI test is a file of its own, and the program adds its promise label | A bad test can't take the others with it, and the label comes from one place |
| B2 | There is also a second try if a test was thrown out and the verdict is already `READY` | The lost test may have been the one that catches the bug |
| B3 | If the model names no promise, no tests are written, and the rules judge the existing tests | A test has to belong to a promise at risk |
| B4 | A refusal, a cut-off answer or an answer in the wrong shape means `CAN'T TELL` | The plan says so for any step that didn't finish |
| B5 | The model and effort are set in the code, not in `.env` | A setting on one machine can't change the experiment |

## Results on the practice changes

One round was enough to meet the early stop in D6. The figures are the same in all three repeats, from [r-04-round-1.txt](../../experiment/practice/results/r-04-round-1.txt).

| | Bugs caught | Bugs called `READY` | False alarms | Good changes called `READY` | `CAN'T TELL` | Cost per change |
|---|---|---|---|---|---|---|
| Tests only | 1 of 3 | 2 of 3 | 0 of 3 | 3 of 3 | 0 | $0 |
| AI review | 3 of 3 | 0 of 3 | 0 of 3 | 3 of 3 | 0 | $0.0008 |
| Assistant | 3 of 3 | 0 of 3 | 0 of 3 | 2 of 3 | 1 good change | $0.0035 |

The one `CAN'T TELL` is p06, which adds a method (D7).

## Consequences

- **The AI review did better than the assistant on the practice changes**, at under a quarter of the cost. Six changes are too few to say which is better.
- The bar asks the assistant to catch more bugs than the AI review. If the review catches all 10, the assistant can't pass, however well it does.
- What the assistant adds is proof: a test that anyone can run again. The bar doesn't measure that.
- The prompts were written by Claude, after seeing the practice changes and their results in R-03. Nothing in them refers to a practice change, but they aren't independent of the six.
- A Claude model wrote the changes and is also checking them ([ADR 0020](0020-changes-and-answers.md)).
- The AI says which promise its test checks. No rule can confirm that it is right.
- `tests/test_frozen.py` fails if the model, the effort or a file that shapes a prompt changes.
