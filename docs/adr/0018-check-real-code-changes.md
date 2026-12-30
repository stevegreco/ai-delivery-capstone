# ADR 0018: Test the idea on real code changes first

- **Status:** Accepted by Steve, 2026-12-29: decisions D1–D8 and this text. Drafted by Claude
- **Date:** 2026-12-29
- **Decider:** Steve Greco
- **Issues:** R-01 to R-05 ([REVISED.md](../plan/REVISED.md))
- **Builds on:** [ADR 0003](0003-llm-provider.md) (one model adapter), [ADR 0007](0007-model-per-task.md) (a model for each task), [ADR 0010](0010-readiness-explanation.md) (rules decide readiness)

## Context

The supplied data describes software that doesn't exist. The app can check that a test is recorded and passed, but not whether it would catch a bug. The revised project checks real code changes instead. A small experiment comes first, to find out whether an assistant does this better than running the existing tests or asking AI once.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1 | Where the code goes | Service and changes in `experiment/`, assistant in `src/delivery_assurance/change_check/`, all on the `revised` branch | A separate repository |
| D2 | The service | Plain Python and pytest | A FastAPI service with Postgres |
| D3 | The promises | Five: the standard refund deadline, the premium deadline, never more than was paid, a repeated request pays once, and manager approval over $500 | Another set |
| D4 | Who makes the 20 changes | A separate session drafts about 30 and Steve picks 20. They stay on their own branch until scoring | The session that builds the assistant |
| D5 | Running AI-written tests | A Docker container with no network, no secrets and a time limit | Directly on the machine |
| D6 | How small bugs are made | Our own script with a few fixed edits | A mutation testing package, or AI |
| D7 | Model | Start with Haiku 5.5 on the practice changes, move up only on evidence, and freeze the choice before scoring | Start with Sonnet 5.6 |
| D8 | What counts as success | The [bar in the plan](../plan/REVISED.md#decisions), set before anything is built | A bar chosen after seeing results |

## Consequences

- The experiment can fail. If it misses the bar, Steve decides whether to change the approach or stop, and no screens will have been built for it.
- The 20 changes can be used for a fair score only once. After that, tuning needs new ones.
- The session that builds the assistant must not open the branch holding the 20 changes. Nothing technical prevents it, so this depends on following the rule.
- `main` keeps the original capstone, also tagged `capstone-original`. The tag `capstone-one-app` marks the app before this work.

## Amendment, 2026-12-29: the old app is removed first

Steve decided to remove the old app from `revised` before R-01, and approved this text on 2026-12-30. The plan had left that until after R-05. The model adapter (`llm/`), its cost log and the decision records stay. The cost is that reusing any other part means copying it back from `capstone-one-app`.
