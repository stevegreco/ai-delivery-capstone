# ADR 0013: Agentic test execution on the mock runner

- **Status:** Accepted, 2026-12-28 (Steve approved D1–D6 and the build choices below; drafted by Claude). D6 amended 2026-12-28, see the end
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

Choices made while building, within these decisions (confirmed by Steve, 2026-12-28):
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

## Amendment, 2026-12-28: a run can also be approved in the app (W8-15)

*Approved by Steve, 2026-12-28. Amends D6 and records the W8-15 decisions.*

D6 kept approval on the command line because a page needs a run that can be saved and resumed. The app now has that, in `agent_runs.py`. `uv run agent-run` works as before, through the same loop, checks and gate.

**What changed**

- **A run can wait in the database.** Started from the app, it stops at the proposal and saves the conversation, the steps, the turns used, the cost so far and the proposed run. It survives a restart. It expires after 24 hours, and an expired run can't be approved.
- **Approving checks again.** Up to a day can pass, so the test's eligibility and its recorded runs are read again:
  - If the test may no longer run, the run ends as `NO_LONGER_ELIGIBLE`.
  - If the test has a newer run, or a warning the proposal didn't show, nothing runs and the person is asked again with the new warning. An approval names the version of the proposal it was given for, so an old tab can't approve what it didn't show.
- **Approving and running are one step.** The checks, the approval and the mock run are one database transaction on a locked row, with no model call in it. So two clicks can't both count, and an approval is never left unused. Only then does the agent continue, to read the result and explain it.
- **A run is paid for once.** The app won't start a run while one for the same requirement and environment is waiting, approved or working. The command line isn't held back by this.
- **New states:** `WAITING_FOR_APPROVAL`, `APPROVED`, `RUNNING`, `EXPIRED`, `NO_LONGER_ELIGIBLE`, `FAILED` (a model call raised an error) and `INTERRUPTED` (the program stopped). A working run holds a database lock that disappears with its process. That is how an interrupted run is told from a slow one.

**What stays the same**

- An approval covers one exact run and is used once, by the same database rule. A rejection ends the run.
- The turn limit covers the whole run: turns used before the pause count. Every other stop and the summary checks still apply.
- Mock results never count toward readiness.
- The approver's name is still a claim. The app has no sign-in ([ADR 0008](0008-ui-stack.md)).

**Consequences**

- If the model fails after an approval, the run ends as `FAILED` and keeps its mock result, without an explanation. It can't be continued. A new run needs a new approval.
- If the agent's prompt version changes while a run waits, the run can't be approved and ends as `EXPIRED`. The old conversation would no longer match the new instructions.
- The saved conversation includes the model's own turns, which the provider needs back unchanged. The adapter now hands them over as plain data, so nothing outside it depends on the provider's types.
- This replaces the last consequence above: an approval no longer has to come from the terminal that is waiting.
