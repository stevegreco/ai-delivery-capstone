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
- **The held-out check is built and waits for labels.** Nobody had labelled the W5-02 criteria for clarity, so there was nothing to score against. Fifteen of them, never seen in tuning, are frozen in [held_out_cases.csv](../labels/held_out_cases.csv). `uv run eval-held-out` refuses to call the model until a person has labelled all 15.
- **An early warning from data we already had.** Of the 21 AI-written criteria that were approved, the classifier now rates 20 `AMBIGUOUS`. Eight of those were approved exactly as drafted, and Opus with the v6 prompt had rated all eight `TESTABLE`. Either the approvals were too lenient or Haiku with v7 is too strict on wording it hasn't seen. Claude made five of the eight and Steve three, before anyone had labelled them for clarity, so they can't settle it. The held-out labels can. Meanwhile, read the unclear-criteria count as a list to check, not a measurement.
- **One run each.** Scenarios that use a model can change between runs.
- **Prompt injection:** the planted text was ignored in all 30 runs, with or without the new rule ([results](prompt-injection.md)).
