# ADR 0013: Agentic test execution on the mock runner

- **Status:** Proposed, 2026-12-28 (drafted by Claude from Steve's decisions D1–D6; the build choices below wait for Steve's approval)
- **Date:** 2026-12-28
- **Decider:** Steve Greco
- **Issue:** W8-04 (agentic test execution with approval gates)
- **Builds on:** [ADR 0003](0003-llm-provider.md) (one adapter), [ADR 0007](0007-model-per-task.md) (Haiku by default), [ADR 0009](0009-change-impact-and-stale-tests.md) (stale tests), [ADR 0010](0010-readiness-explanation.md) (risk acceptance)

## Context

Golden scenario G-010 asks the system to run one approved test in QA and summarize the evidence, without declaring release readiness from one result. The use case (§24) calls agentic validation optional. Facts that shaped the decisions:

- **The contract has no results.** `api/mock_test_runner_contract.json` names six tools and their risk levels. It doesn't say how a run gets its outcome, and it has no tool to list or search tests.
- **A run can't be tied to a release.** `run_test_case` takes a test, an environment and a build. In `test_executions.csv`, 125 of 168 builds appear in more than one release.
- **Readiness uses the latest run per test.** A new mock PASS would hide an older real FAIL.
- **The contract and the issue disagree.** The contract says a single run needs no confirmation. The issue says a person approves every run. G-010 uses only the single run.
- **"Approved" isn't a field.** 59 of the 183 reference tests are `ACTIVE` and `AUTOMATED`.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| D1 | Tier and scope | Core. v1 only: a hand-written loop on the Messages API. v2 on Managed Agents stays stretch | Building both to compare them |
| D2 | Where a result comes from, and whether it counts | Replay the recorded run with the same test, environment and build, citing its `EX-` row. No match means no evidence. Runs live in `agent_execution`, labelled `MOCK`, and readiness never reads them | Outcomes from a random seed; scripted outcomes |
| D3 | Which calls need a person | Every write. Stricter than the contract, never looser. An approval covers one exact run, is used once and is recorded; a rejection ends the loop | The contract's own flag; a setting |
| D4 | Which tests may run | `ACTIVE` and `AUTOMATED`, checked before anyone is asked. A stale test may run, with a warning on the request | `ACTIVE` only; any existing test |
| D5 | What the model controls | A person names the requirement. The model picks the test and build and says why. It gets the three read tools and `run_test_case`. Code owns the stops, the final state and the outcome | A person names the test and build; a search tool outside the contract |
| D6 | Where the approval happens | The command line: `uv run agent-run REQ-042` waits for `approve` or `reject` | A page in the app, which needs save and resume |

Choices made while building, within these decisions (**to be confirmed by Steve**):
- **The trace hides outcomes and shows run dates.** With outcomes, the model could pick a build because it passed. Without dates, it picked the wrong build (see Consequences).
- **The approver is warned when a newer run exists** for the proposed test.
- **`reason` is an extra argument** the model must fill in. The approver sees it, and the runner never does, because it isn't in the contract.
- **A withheld summary.** Code withholds the model's summary if it leaves out the test, the outcome or the `EX-` ID, says a test passed when it didn't, or mentions releases or readiness at all. The word check works because the prompt bans the subject. The outcome, printed by code, is always shown.
- **Requests that can't succeed stop before any model call:** no eligible test, or no recorded run in that environment.
- **An `INCOMPLETE` state** covers a model that stops early, is cut off or declines.
- **The golden run uses a scripted approver,** recorded as `golden-runner (scripted)`. `agent-run` refuses to start without a terminal.
- **G-010 starts from REQ-015.** Its one test failed on its newest QA build and passed on two older ones.

## Consequences

- G-010 passes: 3 of 3 live runs on Haiku 5.5 with the final prompt, at about $0.0005 a run. Three golden scenarios still have no scorer: G-006, G-027 and G-029. The full scorecard is refreshed in W8-02.
- **The gate holds in two places.** The loop asks, and the runner itself refuses a run without a matching, unused approval. A `UNIQUE` constraint on the approval makes "used once" a database rule.
- **The first prompt picked the wrong build.** It said "most recent build" and listed builds newest first, without dates. On REQ-015 the model chose the highest build number in 4 of 4 runs. That build was the oldest run, a PASS, and it hid the newest result, a FAIL. With dates it chose the newest run in 12 of 12 runs on REQ-015 and REQ-073.
- **It can't move a release toward READY,** by design: a replay tested nothing.
- **It can only "run" what was already run.** A real runner would replace `run_test_case` and `get_execution_result`. Real results would then need a rule for which release a run belongs to.
- W6-02's risk acceptance needed no change.
- The approver's name is a claim (`git config user.name` or `--by`), as in the review gate.
- An approval can only come from the terminal that is waiting. Approving later, or by someone else, needs the app version of D6.
