# ADR 0007: Which model handles which task

- **Status:** Accepted, 2026-12-23 (drafted by Claude from Steve's decision of 2026-12-22; corrected after Steve questioned the Haiku result; approved by Steve). **Amended 2026-12-28:** the AC classifier moves to Sonnet 5.6 (drafted by Claude from Steve's decision; approved by Steve)
- **Date:** 2026-12-22
- **Decider:** Steve Greco
- **Issue:** W6-03 (Compare two or more models)
- **Builds on:** [ADR 0003](0003-llm-provider.md) (one provider behind an adapter), [ADR 0006](0006-golden-scoring.md) (golden scoring)

## Context

Every AI feature used one model, set by `LLM_MODEL`. ADR 0003 left the model and effort per task to this comparison. Steve's direction for it: track tokens and cost closely, don't pay for an expensive model without a reason, and be able to defend the choice.

Haiku 5.5, Sonnet 5.6 and Opus 5.6 each did the same three tasks 3 times at medium effort, with Haiku 5.5 as the judge for all of them. Haiku also ran at low effort. Full figures: [model-comparison.md](https://github.com/stevegreco/ai-delivery-capstone/blob/capstone-one-app/eval/results/model-comparison.md).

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

**Haiku didn't beat the larger models.** Two rows look that way, and neither holds up:
- Opus's 2 unclear ACs passed as testable are one AC (AC-0020) in 2 of 3 runs. It got two other ACs with the same text right every time.
- Sonnet's 10 misses all call an AMBIGUOUS AC INCOMPLETE. On the question that matters more, clear or unclear, Sonnet was right 45 of 45 times, and Haiku and Opus 43 of 45.

The task is short, and its prompt spells out the rules, which helps a small model keep up. On drafting tests, the harder task, both larger models did better.

The judge was tested first, on 36 drafted tests labeled by a Claude subagent that saw no verdicts. 12 of them carried a planted error ([judge-comparison.md](https://github.com/stevegreco/ai-delivery-capstone/blob/capstone-one-app/eval/results/judge-comparison.md)):

| Judge | Planted errors missed | Good tests flagged | Cost per 100 tests |
|---|---|---|---|
| Haiku 5.5, prompt v1 | 0/36 | 19/69 | $0.022 |
| **Haiku 5.5, prompt v2** | 0/36 | 6/69 | $0.021 |
| Sonnet 5.6, prompt v1 | 0/36 | 0/69 | $0.331 |
| Opus 5.6, prompt v1 | 0/36 | 1/69 | $0.517 |

## Decision

| Task | Model | Why |
|---|---|---|
| Check whether an AC is clear | **Haiku 5.5** | Good enough, not better. By majority of 3 runs it got 14 of 15 ACs right, the same as Opus, at about a twentieth of the cost. Its misses only sent a clear AC back or mixed up the two kinds of unclear |
| Draft tests | **Sonnet 5.6** | It covered more of the golden topics. Haiku left out the changed-payload test for a reused idempotency key in 2 of 3 runs, and a reviewer can't easily notice a test that isn't there. Sonnet cost about half as much as Opus, with similar results |
| Explain release readiness | **Haiku 5.5** | Every summary passed the code checks, at about a ninth of Sonnet's cost |
| Judge | **Haiku 5.5**, prompt v2 for drafted tests | It missed no planted error, at about a fifteenth of Sonnet's cost. The extra false alarms cost some reviewer time |

**Effort is medium for all of them.** Low effort made Haiku cheaper but worse at checking ACs and drafting tests.

## Amendment, 2026-12-28: the AC classifier moves to Sonnet 5.6

The first row of the decision table no longer holds. It rested on 15 ACs the prompt had been tuned on. W8-02 checked the classifier on 15 AI-written criteria it had never seen, labelled by Steve first, with the same prompt and 3 runs each:

| | Haiku 5.5 | Sonnet 5.6 |
|---|---|---|
| Testable or not, matching Steve | 29/45 | 39/45 |
| Exact label, matching Steve | 23/45 | 26/45 |
| Unclear criteria passed as testable | 0 | 0 |
| Cost per criterion | $0.0004 | about $0.006 |

- **Why:** Haiku flagged almost everything as unclear, and a flag on every criterion tells a reviewer nothing.
- **Not taken:** changing the prompt, which would need newly labelled criteria to prove; Opus, which wasn't run on this set because Sonnet passed the 80% bar proposed before it ran; keeping Haiku and reporting the score.
- **How:** `LLM_MODEL_AC_CLASSIFIER` sets the model. A saved label counts only for the model that made it, so changing the model means rating the criteria again (443 criteria, $2.22).
- **Risk:** the 15 criteria that exposed Haiku also picked Sonnet, so its score is slightly flattering.

## Options considered

| Option | For | Against |
|---|---|---|
| **Choose per task** | Pays more only where a cheaper model fell short | More than one model to configure, price and re-test |
| Haiku for everything | Cheapest and simplest | Leaves gaps in drafted tests that are hard to see |
| Opus for everything | Most labels right; no summary flagged | About 14 to 20 times Haiku's cost, and no better than Sonnet at drafting tests |
| Choose by cost per useful result alone | One number | Favors low effort, which is wrong more often. Quality has to clear a bar first |

Two cheaper classifiers were already ruled out in W3-03 ([ac-classifier.md](https://github.com/stevegreco/ai-delivery-capstone/blob/capstone-one-app/eval/results/ac-classifier.md)): the vague-word rule matched 27/45 labels and the OpenAI Decisions API 12/45. Both passed unclear ACs as testable.

## Consequences

**Positive**
- Quality claims rest mainly on hand labels and code checks. Judge flags are reported separately.
- Drafting and judging now use different models, so the judge is less likely to share the drafter's blind spots.
- Tokens, cost and latency are logged for every call and grouped by workflow, so the comparison can be repeated when models or prices change.

**Negative / risks**
- **The rule for choosing changed after the results.** The bar proposed beforehand allowed 1 label in 45 below the best model. Haiku is 2 below, so it would have failed. The choice accepts that gap for the lower cost. An earlier Haiku run on the same ACs scored 39/45, so a gap of 2 is within its own run-to-run variation.
- **The samples are small:** 15 labeled ACs in 5 text patterns, 4 ACs for drafting, and 3 summaries per model. Repeats show stability, not more cases.
- **The classifier prompt was tuned on the same 15 ACs**, with Opus 5.5.
- **The judge evidence is limited.** Only 1 of its 24 real tests was labeled bad, and Haiku missed it. Prompt v2 was written after seeing Haiku's mistakes, some of them on the same tests. No person reviewed the labels.
- **Haiku judging Haiku** still applies to readiness summaries. That judge has its own prompt and hasn't been evaluated. It flagged all 3 of Haiku's summaries.

**Follow-up**
- **Done 2026-12-23:** `LLM_MODEL_TEST_GENERATION` sets the drafting model, and the judge stays on `LLM_MODEL`. Unset, drafting uses `LLM_MODEL` too. A model named in code, as the comparison does, wins over both.
- **All three models usually left out the expired-session test** (G-009). That points to the prompt or the evidence, not the model.
- **Not measured:** drafting improved ACs, answering questions from the documents, and reading the diagram. They stay on the default, Haiku, without evidence from this comparison.
- **Cost per *accepted* test** needs review decisions, so it isn't known yet.
