# ADR 0006: How the golden scenarios are scored

- **Status:** Accepted, 2026-12-17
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

## Amendment, 2026-12-09: scoring generated tests (W5-03)

*Approved by Steve, 2026-12-15. Records W5-03 decision D8.*

G-005 and G-009 list in prose what the generated tests should cover. Generated wording never matches that exactly, so D3's "no LLM matching" can't hold for them.

- **The generator sees only the golden's request**, never its expected answer.
- **Code splits the expected answer into items.** One LLM call names the test that covers each item, or none.
- **Code decides.** The state is `TEST_DRAFT` only if every item has a test that exists and wasn't `BLOCKED`, and every test is tied to an `APPROVED` AC. Otherwise it is `TEST_DRAFT_INCOMPLETE`, which fails.
- **The goldens name no requirement,** so we chose the ACs: AC-0091 for G-005, and AC-0191, AC-0193 and AC-0194 for G-009.
- **Tests made for scoring are stored as `EVAL`**, so they never enter the review queue. `--reuse-tests` scores stored tests without generating new ones.

**Consequences.** These two results can change between runs, unlike the SQL scenarios. The matcher has no labelled set behind it, so its matches need a manual check, following [the review process](https://github.com/stevegreco/ai-delivery-capstone/blob/capstone-one-app/docs/review-process.md). (Changed 2026-12-15: this first said Steve would check the first run by hand. He delegated that one to Claude.) A test with a placeholder in its expected result can count here and still be refused at review: the golden asks whether the right tests were drafted, and the review gate asks whether they can be run.

## Amendment, 2026-12-15: a person can correct a match (W8-05)

*Approved by Steve, 2026-12-15. Records W8-05 decisions D3 and D6.*

- **Each scoring run's matches are saved**, with the LLM's reasons, so they can be checked in the app.
- **The corrected result sits beside the original and never replaces it.** Code works it out with the same rule: every item needs a test, and every test an `APPROVED` AC. Items nobody has checked keep the LLM's match.
- **The scorecard still reports the LLM's result.** Read it together with the Golden matches page.

## Amendment, 2026-12-18: D4 closed (W6-02)

D4 left open whether to change the defect rule or the goldens. [ADR 0010](0010-readiness-explanation.md) D1 closes it: the rule stays, because Doc 05 §4 governs and names only S1 and S2. G-022 to G-026 are recorded as wrong goldens and stay failing in the scorecard, with that reason.

## Amendment, 2026-12-28: scoring the last three questions (W8-02)

*Approved by Steve, 2026-12-28. Records W8-02 decision D7.*

G-006, G-027 and G-029 ask a question in prose. Each runs the real grounded-answer flow and passes only if:

- **every document the golden lists is cited**, so here documents gate the result, unlike D2; and
- **every key fact in the golden's expected analysis is stated**, checked by fixed patterns, one claim at a time.

Only claims the judge marked `SUPPORTED` count. The search returns 10 passages, not the Ask page's 5, because these questions span several documents. The number was chosen after looking at what the search returns for them, so it isn't a blind choice.

**Consequences.** The patterns can miss a fact in unusual words, which fails a good answer. The scorecard names what was missing, so a person can tell the two apart. The search doesn't return DOC-05 for G-027 even at 20 passages, so that scenario fails until retrieval changes.

## Amendment, 2026-12-28: results are also saved as data (W8-14)

*Approved by Steve, 2026-12-28. Adds to D7.*

`uv run golden-eval` also saves each run as data in `eval/results/golden-runs/`. The AI quality page shows the newest run that scored every scenario.
