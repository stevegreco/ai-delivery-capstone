# Final evaluation (W8-02, 2026-12-28)

All 30 golden scenarios are scored for the first time: **23 pass, 7 fail**. Details per scenario are in the [scorecard](golden-scorecard.md).

| | Week 3 (`w3-04`) | Now (`w8-02`) |
|---|---|---|
| Pass / fail / not implemented | 15 / 5 / 10 | 23 / 7 / 0 |
| Decision state correct, of those scored | 15 of 20 (75%) | 23 of 30 (77%) |
| Requirement-ID precision / recall | 1.00 / 1.00 (n=16) | 1.00 / 1.00 (n=16) |
| Model | Opus 5.5 | Haiku 5.5, with Sonnet 5.6 drafting tests |
| Cost | $0.06 | $0.15 |

The 20 scenarios scored in Week 3 gave the same results. The gain is the 10 new ones: 8 pass, 2 fail. The two runs used different models, so this compares the system at two dates, not one change.

## The seven failures

- **G-022 to G-026:** the goldens want `REVIEW_REQUIRED` for S3/S4 defects, even closed ones. Doc 05 §4 names only S1 and S2, so the rule stays ([ADR 0010](../../docs/adr/0010-readiness-explanation.md)).
- **G-027, evidence after a checkout timeout:** a retrieval miss. All 13 claims were supported and every key fact was there, but the search never returned DOC-05, which the golden requires.
- **G-029, sources that disagree:** the answer reached the right conclusion, that the current approved version wins. It fails on two counts:
  - It cited DOC-02's copy of the risk table, not DOC-05.
  - It said not to choose by similarity, but no passage it was given says that, so the judge marked the claim `PARTIAL` and it didn't count.

Neither prompt nor search was changed after seeing G-027 and G-029 fail.

## The first approved AI test

| R26.10 | Before | After |
|---|---|---|
| Decision | `BLOCKED` | `BLOCKED` |
| Release-blocking requirements with no active test | 5 | 4 |
| P0/P1 tests not run | 9 | 10 |

REQ-005's criterion was unclear and no document defines cart persistence. The AI's rewrite left placeholders and asked the owner. Steve set the rule and approved `AC-0015-G1`, then approved `TC-G0001`, drafted from it. The decisions are #2996 to #2998. The test hasn't been run, and it doesn't cover the fail-closed security controls in REQ-005's description.

## How far to trust this

- **The goldens are not held out.** The test-drafting prompt was changed after G-005 failed, and the classifier prompt was tuned on the 15 labelled criteria.
- **The classifier was too strict on new wording, so it moved from Haiku to Sonnet.** Steve labelled 15 criteria never seen in tuning, before any model rated them. Each model then rated each one 3 times, with the same prompt:

  | | Haiku 5.5 ([results](held-out-haiku-5-5.md)) | Sonnet 5.6 ([results](held-out-sonnet-5-6.md)) |
  |---|---|---|
  | Testable or not, matching Steve | 29/45 (64%) | 39/45 (87%) |
  | Exact label, matching Steve | 23/45 (51%) | 26/45 (58%) |
  | Unclear criteria passed as testable | 0 | 0 |
  | The 5 criteria both labellers called testable | 2/15 | 12/15 |

  - **Testable or not is the score that matters.** It decides whether the app flags a criterion. Most of Sonnet's exact-label misses say `INCOMPLETE` where Steve said `AMBIGUOUS`, and both are flagged.
  - **Always answering `AMBIGUOUS`** would score 60% on the exact label, so neither model's exact-label score is strong.
  - **Sonnet was chosen after Haiku's score was seen.** The prompt wasn't changed, but the same 15 criteria picked the model, so 87% is slightly flattering. An earlier Sonnet run on them scored 38/45.
  - **Second opinion.** A Claude agent that saw only the guide and the criteria labelled the same 15 ([labels](../labels/held_out_labels_agent.csv)). It matched Steve on testable or not in 14 of 15, and on the exact label in 10. The one real difference is C52, whose target is an unfilled placeholder: Steve said `TESTABLE`, the agent `AMBIGUOUS`. The agent isn't independent, because the classifier is also Claude, and Steve's labels stay the answer key.
  - **Limits.** 15 criteria, one pass by each labeller.
- **What changed in the app.** Every saved label was made again with Sonnet. R26.10 went from 125 to 112 unclear of 137. Of the 22 approved AI-written criteria, 5 are now rated unclear, down from 20. The release decision didn't move, because labels are information only. The scorecard's golden run used Haiku for the classifier; the six ambiguity goldens were run again on Sonnet and still pass.
- **The injection result for the classifier is from Haiku.** It hasn't been repeated on Sonnet.
- **One run each.** Scenarios that use a model can change between runs.
- **Prompt injection:** the planted text was ignored in all 30 runs, with or without the new rule ([results](prompt-injection.md)).
