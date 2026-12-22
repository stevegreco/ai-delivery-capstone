# ADR 0007: Which model handles which task

- **Status:** Proposed (drafted by Claude from Steve's decision of 2026-12-22; awaiting Steve's edits and approval)
- **Date:** 2026-12-22
- **Decider:** Steve Greco
- **Issue:** W6-03 (Compare two or more models)
- **Builds on:** [ADR 0003](0003-llm-provider.md) (one provider behind an adapter), [ADR 0006](0006-golden-scoring.md) (golden scoring)

## Context

Every AI feature used one model, set by `LLM_MODEL`. ADR 0003 left the model and effort per task to this comparison. Steve's direction for it: track tokens and cost closely, don't pay for an expensive model without a reason, and be able to defend the choice.

Haiku 5.5, Sonnet 5.6 and Opus 5.6 each did the same three tasks 3 times at medium effort, with Haiku 5.5 as the judge for all of them. Haiku also ran at low effort. Full figures: [model-comparison.md](../../eval/results/model-comparison.md).

| | Haiku 5.5, low | Haiku 5.5 | Sonnet 5.6 | Opus 5.6 |
|---|---|---|---|---|
| **Check whether an AC is clear:** labels matching Steve's | 37/45 | 41/45 | 35/45 | 43/45 |
| ...unclear ACs passed as testable | 0 | 0 | 0 | 2 |
| ...clear ACs flagged | 4 | 2 | 0 | 0 |
| ...cost per AC | $0.0002 | $0.0003 | $0.0046 | $0.0065 |
| **Draft tests:** passed the code checks | 45/53 | 49/52 | 57/57 | 60/60 |
| ...golden topics covered | 22/27 | 22/27 | 25/27 | 24/27 |
| ...cost per usable test, judging included | $0.0005 | $0.0008 | $0.0077 | $0.0142 |
| **Explain readiness:** passed the code checks | 3/3 | 3/3 | 3/3 | 3/3 |
| ...flagged by the judge | 2 | 3 | 1 | 0 |
| ...cost per usable summary, judging included | $0.004 | $0.004 | $0.037 | $0.061 |

The judge was tested first, on 36 drafted tests labeled by a Claude subagent that saw no verdicts. 12 of them carried a planted error ([judge-comparison.md](../../eval/results/judge-comparison.md)):

| Judge | Planted errors missed | Good tests flagged | Cost per 100 tests |
|---|---|---|---|
| Haiku 5.5, prompt v1 | 0/36 | 19/69 | $0.022 |
| **Haiku 5.5, prompt v2** | 0/36 | 6/69 | $0.021 |
| Sonnet 5.6, prompt v1 | 0/36 | 0/69 | $0.331 |
| Opus 5.6, prompt v1 | 0/36 | 1/69 | $0.517 |

## Decision

| Task | Model | Why |
|---|---|---|
| Check whether an AC is clear | **Haiku 5.5** | It never passed an unclear AC as testable, the error that lets a bad AC through. Opus did so twice, at about 20 times the cost |
| Draft tests | **Sonnet 5.6** | It covered more of the golden topics. Haiku left out the changed-payload test for a reused idempotency key in 2 of 3 runs, and a reviewer can't easily notice a test that isn't there. Sonnet cost about half as much as Opus, with similar results |
| Explain release readiness | **Haiku 5.5** | Every summary passed the code checks, at about a ninth of Sonnet's cost |
| Judge | **Haiku 5.5**, prompt v2 for drafted tests | It missed no planted error, at about a fifteenth of Sonnet's cost. The extra false alarms cost some reviewer time |

**Effort is medium for all of them.** Low effort made Haiku cheaper but worse at checking ACs and drafting tests.

## Options considered

| Option | For | Against |
|---|---|---|
| **Choose per task** | Pays more only where a cheaper model fell short | More than one model to configure, price and re-test |
| Haiku for everything | Cheapest and simplest | Leaves gaps in drafted tests that are hard to see |
| Opus for everything | Most labels right; no summary flagged | About 14 to 20 times Haiku's cost, and no better than Sonnet at drafting tests |
| Choose by cost per useful result alone | One number | Favors low effort, which is wrong more often. Quality has to clear a bar first |

Two cheaper classifiers were already ruled out in W3-03 ([ac-classifier.md](../../eval/results/ac-classifier.md)): the vague-word rule matched 27/45 labels and the OpenAI Decisions API 12/45. Both passed unclear ACs as testable.

## Consequences

**Positive**
- Quality claims rest mainly on hand labels and code checks. Judge flags are reported separately.
- Drafting and judging now use different models, so the judge is less likely to share the drafter's blind spots.
- Tokens, cost and latency are logged for every call and grouped by workflow, so the comparison can be repeated when models or prices change.

**Negative / risks**
- **The rule for choosing changed after the results.** The bar proposed beforehand allowed 1 label in 45 below the best model. Haiku is 2 below, so it would have failed. The choice rests on the type of error instead.
- **The samples are small:** 15 labeled ACs in 5 text patterns, 4 ACs for drafting, and 3 summaries per model. Repeats show stability, not more cases.
- **The classifier prompt was tuned on the same 15 ACs**, with Opus 5.5.
- **The judge evidence is limited.** Only 1 of its 24 real tests was labeled bad, and Haiku missed it. Prompt v2 was written after seeing Haiku's mistakes, some of them on the same tests. No person reviewed the labels.
- **Haiku judging Haiku** still applies to readiness summaries. That judge has its own prompt and hasn't been evaluated. It flagged all 3 of Haiku's summaries.

**Follow-up**
- **The app doesn't do this yet.** It still uses `LLM_MODEL` (Haiku) for every task. Drafting needs its own model setting, with the judge kept on Haiku.
- **All three models usually left out the expired-session test** (G-009). That points to the prompt or the evidence, not the model.
- **Not measured:** drafting improved ACs, answering questions from the documents, and reading the diagram. They stay on the default, Haiku, without evidence from this comparison.
- **Cost per *accepted* test** needs review decisions, so it isn't known yet.
