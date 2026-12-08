# ADR 0006: How the golden scenarios are scored

- **Status:** Draft, waiting for Steve's review
- **Date:** 2026-12-08
- **Decider:** Steve Greco
- **Issue:** W3-04 (golden-scenario evaluation runner)
- **Builds on:** [ADR 0002](0002-delivery-model.md) (delivery model), [ADR 0004](0004-chunking-and-retrieval.md) (retrieval)

## Context

The dataset ships 30 golden scenarios (`developer_aid/golden_delivery_assurance_scenarios.csv`). Each one gives an `expected_decision_state`. Some also list expected requirement and document IDs. Every later change (W5 generation, W6 readiness and model comparison, W7 caching) needs one repeatable number to show whether it made the system better or worse.

Four facts about the goldens shaped the scoring:
- **Different vocabulary.** The goldens use states like `GAP_IDENTIFIED`, `CLARIFICATION_REQUIRED` and `RESPOND`. The code returns `BLOCKED`/`REVIEW_REQUIRED`/`READY` (readiness) and `TESTABLE`/`AMBIGUOUS`/`INCOMPLETE` (classifier).
- **IDs are often blank.** Only COVERAGE_GAP, AMBIGUITY (G-017–021) and DEFECT_IMPACT list expected requirement IDs.
- **The goldens disagree with readiness v0 on defects.** G-022–026 expect `REVIEW_REQUIRED` for S3/S4 defects, closed ones included. Doc 05 §4, as encoded in W2-04, makes S3/S4 `INFO` and ignores closed defects.
- **Not everything is built yet.** Test generation, change impact, readiness summaries and execution land in W5–W8.

## Decisions

| # | Decision | Choice |
|---|---|---|
| D1 | Which scenarios are scored now | 20 scenarios: COVERAGE_GAP ×6, AMBIGUITY ×6, DEFECT_IMPACT ×5, G-002, G-003, G-007. The other 10 report `NOT_IMPLEMENTED` and gain a scorer when their issue lands |
| D2 | Metrics | Decision-state exact match for every scored scenario. Requirement-ID precision and recall where the golden lists IDs. Document recall for retrieval only, reported but not part of PASS. **PASS = state matches and, where scored, requirement IDs match exactly** |
| D3 | Mapping native output to golden states | A fixed table, with no fuzzy or LLM matching. Requirement listed by `requirement_gaps` → `GAP_IDENTIFIED`. Classifier `AMBIGUOUS`/`INCOMPLETE` → `CLARIFICATION_REQUIRED`, `TESTABLE` → `RESPOND`. Readiness and defect impacts keep their own names |
| D4 | DEFECT_IMPACT disagreement | Scored honestly and left failing, with a note in the scorecard. Whether to change the rule or the golden is a separate decision |
| D5 | Scenarios with no ID or release | G-002 scores the decision state only. The manual baseline (REQ-065, REQ-117) appears as a reference, not as the oracle. G-007 runs readiness on the first release with an open in-scope S1 and expects `BLOCKED` with an `OPEN_S1_DEFECT` reason |
| D6 | LLM cost | AMBIGUITY calls Claude live, about $0.06–0.08 per run on Opus 5.5, and the estimate is printed first. `--skip-llm` makes the run free |
| D7 | Outputs | `uv run golden-eval` writes `eval/results/golden-scorecard.md`. `--baseline LABEL` also saves `eval/baselines/golden-LABEL.json` |

**G-003 follows ADR 0004** (Steve confirmed this on 2026-12-08). The scorer runs the default search, where archived documents are filtered out before ranking, and expects only current sources. It then runs the search again with archived documents allowed and checks that every archived hit is labelled with its superseding document. An earlier draft of D2 would have ranked everything together and looked at where DOC-98 landed. That would have tested a path ADR 0004 rejected: DOC-98 ranks first when it competes on similarity.

## Consequences

- **Baseline `w3-04`:** 15 PASS, 5 FAIL (all DEFECT_IMPACT, per D4), 10 NOT_IMPLEMENTED. State accuracy on scored scenarios is 75%. Requirement-ID precision and recall are 1.00 over 11 scenarios. Cost was $0.06.
- **Most passing scenarios are deterministic SQL.** A 100% score on them shows the queries match the golden author's reading of the data. It doesn't show that the reading is right. G-002 shows this: the system finds 8 blocking gaps ("no ACTIVE test"), while the manual baseline found 2 ("no test at all"). The state matches either way.
- **AMBIGUITY passes 6/6, but all 6 ACs are the same "fast" template.** The real held-out test for the classifier is still W5-02's generated ACs.
- **Exact-match PASS is strict.** Any extra or missing requirement ID fails the scenario. That's intended for ID lists that come from SQL. Generated content (W5, W6-02) will need a different scorer, which gets its own decision.
- W6-03 reuses this runner across models, so the scorer interface (scenario in, `Answer` out) has to stay model-agnostic.
