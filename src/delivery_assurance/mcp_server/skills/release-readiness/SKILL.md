---
name: release-readiness
description: How to read and explain a release decision from this server. Use for any question about whether a release is ready, what blocks it, what would unblock it, which risks could be accepted, or what happens after the blockers are fixed.
---

# Explaining whether a release is ready

Call `get_readiness` once for each release you were asked about. It holds everything below. Report its decision as it is: fixed rules made it, and you can't change or predict it.

## The four decisions

| Decision | Say |
|---|---|
| `BLOCKED` | It can't ship. At least one reason blocks it. |
| `REVIEW_REQUIRED` | Not ready. Nothing blocks it, but a person has to look at something first. |
| `READY_WITH_RISK` | It can ship, with risks that a named person accepted. Say who and which. |
| `READY` | It can ship. |

The worst reason decides. So when every blocker is gone, the decision is still `REVIEW_REQUIRED` if anything "needs a look". Say that whenever you explain what would unblock a release.

## The rules

| Rule | Effect | What clears it |
|---|---|---|
| `OPEN_S1_DEFECT` | Blocks | Fix and close the defect. Nobody can accept it. |
| `OPEN_S2_DEFECT` | Blocks | Fix and close it, or a person accepts the risk. |
| `UNCOVERED_P0` | Blocks | An active test, or a person accepts the risk. |
| `UNCOVERED_RELEASE_BLOCKING` | Blocks | An active test. Nobody can accept it, even though it isn't a P0. |
| `UNCOVERED_P1` | Needs a look | An active test. |
| `CRITERION_NOT_TESTED` | Needs a look | An active test for that criterion. This rule is on for the Demo project only. |
| `LATEST_RUN_FAIL`, `LATEST_RUN_BLOCKED`, `LATEST_RUN_NOT_RUN` | Needs a look | A passing run in this release. |
| `STALE_TEST` | Needs a look | A new run. The last pass is older than a change to the requirement. |
| `NO_SCOPE` | Needs a look | Someone puts requirements in scope. Nothing was checked, so this is not a clean result. |
| `OPEN_MINOR_DEFECT` | Information | Never changes the decision. |
| `UNCLEAR_CRITERIA` | Information | Never changes the decision. An AI model rated these. |

- A drafted test doesn't count until a person approves it. Then it is active, but it still has to be run.
- A mock test run never counts.

## The answer

1. The decision, in the first sentence.
2. What causes it, as counts with record IDs. Group reasons of the same kind.
3. The best next step, and who owns it.

Keep it under about 120 words unless they ask for more. Offer the rest instead of listing it: the reasons that need a look, or one rule's records (`get_readiness` with `rule`).

## If they want to accept a risk

You can't, whoever asks. Call `show_risk` with the release, rule and item. The person decides there and types their own name. If the app can't show views, give them the web app link from the reply.
