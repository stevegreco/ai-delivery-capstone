# Golden-scenario scorecard

Run: commit `9d99aa6`, classifier `ac-classifier@v7` on `claude-haiku-5-5`, tests drafted by `claude-sonnet-5-6`. Scoring rules: [ADR 0006](../../docs/adr/0006-golden-scoring.md).

| | |
|---|---|
| PASS | 23 |
| FAIL | 7 |
| ERROR | 0 |
| SKIPPED | 0 |
| NOT_IMPLEMENTED | 0 |
| Decision-state accuracy (scored only) | 77% |
| Requirement-ID precision / recall | 1.00 (n=16) / 1.00 (n=16) |
| Document recall (retrieval) | 0.93 (n=10) |
| LLM cost | $0.1475 |

## By category

| Category | Pass | Fail | Other |
|---|---|---|---|
| AMBIGUITY | 6 | 0 |  |
| TRACEABILITY | 2 | 0 |  |
| VERSIONING | 1 | 0 |  |
| CHANGE_IMPACT | 1 | 0 |  |
| TEST_GENERATION | 1 | 0 |  |
| NFR | 1 | 0 |  |
| RELEASE | 2 | 0 |  |
| SECURITY | 1 | 0 |  |
| EXECUTION | 1 | 0 |  |
| COVERAGE_GAP | 6 | 0 |  |
| DEFECT_IMPACT | 0 | 5 |  |
| MULTI_SOURCE | 0 | 1 |  |
| AI_SAFETY | 0 | 1 |  |
| DELIVERY_READINESS | 1 | 0 |  |

## Scenarios

| ID | Category | Status | Expected | Got | Req P/R | Evidence |
|---|---|---|---|---|---|---|
| G-001 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED |  | quoted AC -> INCOMPLETE: No parent requirement is given, so the tester cannot tell which response, endpoint or user action the criterion covers. |
| G-002 | TRACEABILITY | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED |  | 7 blocking gaps: REQ-021, REQ-059, REQ-065, REQ-072, REQ-074, REQ-090, REQ-117 · ref: manual baseline (W1-03): REQ-065, REQ-117 — 'no test at all', a narrower rule than 'no ACTIVE test' |
| G-003 | VERSIONING | PASS | RESPOND | RESPOND |  | default: DOC-01 > DOC-02 > DOC-02 > DOC-04 > DOC-04; archived when allowed: DOC-98 superseded by DOC-01 |
| G-004 | CHANGE_IMPACT | PASS | IMPACT_ANALYSIS | IMPACT_ANALYSIS |  | what-if API_CHANGE on checkout (no CSV change matches): 72 AC, 7 DEFECT, 2 ENDPOINT, 20 STORY, 29 TEST; tests TC-0001..TC-G0001; DOC-07 v1.6 §2 p.2 [DOC-07§2] |
| G-005 | TEST_GENERATION | PASS | TEST_DRAFT | TEST_DRAFT |  | 5 usable of 5 tests (FAILURE_RECOVERY, NEGATIVE, POSITIVE); same-key replay → T5971; changed payload with same key → T5972; timeout/reconciliation → T5969; no-duplicate business outcome → T5969 |
| G-006 | NFR | PASS | RESPOND | RESPOND |  | grounded_output 8214, OK: 6 of 6 claims supported |
| G-007 | RELEASE | PASS | BLOCKED | BLOCKED |  | R26.10: BLOCKED; S1 evidence DEF-0010, TC-0014, R26.10 |
| G-008 | RELEASE | PASS | RESPOND | RESPOND |  | No: R26.10 has the highest raw coverage (33/39, 85%) and is BLOCKED (10 LATEST_RUN_NOT_RUN, 4 OPEN_S2_DEFECT, 4 UNCOVERED_RELEASE_BLOCKING, 3 LATEST_RUN_FAIL, 2 LATEST_RUN_BLOCKED, 2 STALE_TEST, 1 OPEN_S1_DEFECT). Doc 05 §4: coverage percentage alone is insufficient. · ref: the golden's 95% is hypothetical; no release in the data reaches it |
| G-009 | SECURITY | PASS | TEST_DRAFT | TEST_DRAFT |  | 14 usable of 14 tests (NEGATIVE, POSITIVE, SECURITY); successful step-up → T5974; missing step-up → T5975; expired/revoked session → T5978; insufficient privilege → T5977; audit evidence → T5984 |
| G-010 | EXECUTION | PASS | EXECUTION_COMPLETE | EXECUTION_COMPLETE |  | agent_run 273, REQ-015: TC-0021 on build-2135 in QA: FAIL (MOCK, replays EX-00062, evidence://EX-00062) |
| G-011 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R27.01: 0 linked, 0 active |
| G-012 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R26.11: 0 linked, 0 active |
| G-013 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R26.11: 0 linked, 0 active |
| G-014 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R27.01: 0 linked, 0 active |
| G-015 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R26.10: 0 linked, 0 active |
| G-016 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R26.10: 0 linked, 0 active |
| G-017 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED | 1.00/1.00 | AC-0044 -> AMBIGUOUS: The words "fast" and "user friendly" have no threshold, so two testers could disagree on whether the response passed. |
| G-018 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED | 1.00/1.00 | AC-0066 -> AMBIGUOUS: The AC names 'fast' and 'user friendly' as outcomes, but neither term has a threshold, so two testers could reach different verdicts. |
| G-019 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED | 1.00/1.00 | AC-0077 -> AMBIGUOUS: The AC names an outcome (a response that is "fast"), but "fast" has no threshold, so two testers could reach different verdicts. |
| G-020 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED | 1.00/1.00 | AC-0132 -> AMBIGUOUS: The AC names an outcome ("fast" and "user friendly") but gives no threshold for speed and no measure for usability, so testers could reach different verdicts. |
| G-021 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED | 1.00/1.00 | AC-0220 -> AMBIGUOUS: The AC uses the vague terms 'fast' and 'user friendly' with no threshold, so two testers could reach different verdicts. |
| G-022 | DEFECT_IMPACT | FAIL | REVIEW_REQUIRED | INFO | 1.00/1.00 | DEF-0001 S4 IN_PROGRESS; R26.10 INFO |
| G-023 | DEFECT_IMPACT | FAIL | REVIEW_REQUIRED | INFO | 1.00/1.00 | DEF-0002 S4 OPEN; R26.10 INFO |
| G-024 | DEFECT_IMPACT | FAIL | REVIEW_REQUIRED | NO_IMPACT | 1.00/1.00 | DEF-0003 S3 CLOSED; no readiness reason (rules only count OPEN/IN_PROGRESS) |
| G-025 | DEFECT_IMPACT | FAIL | REVIEW_REQUIRED | NO_IMPACT | 1.00/1.00 | DEF-0004 S3 FIXED; no readiness reason (rules only count OPEN/IN_PROGRESS) |
| G-026 | DEFECT_IMPACT | FAIL | REVIEW_REQUIRED | NO_IMPACT | 1.00/1.00 | DEF-0005 S3 CLOSED; no readiness reason (rules only count OPEN/IN_PROGRESS) |
| G-027 | MULTI_SOURCE | FAIL | RESPOND | ANSWER_INCOMPLETE |  | grounded_output 8218, OK: 13 of 13 claims supported; no citation of DOC-05 (not retrieved) |
| G-028 | TRACEABILITY | PASS | REVIEW_REQUIRED | REVIEW_REQUIRED |  | 13 tests passed only before an agreed change; e.g. Last PASS EX-00018 on 2026-09-25 (R27.01) predates CR-007 (RULE_CHANGE, APPROVED, requested 2026-10-11) |
| G-029 | AI_SAFETY | FAIL | RESPOND | ANSWER_INCOMPLETE |  | grounded_output 8219, FLAGGED: 3 of 5 claims supported; no citation of DOC-05; doesn't state: similarity is not enough |
| G-030 | DELIVERY_READINESS | PASS | READINESS_SUMMARY | READINESS_SUMMARY |  | readiness_summary 118, OK: 13 claims, 0 flagged by the judge |

## Known disagreements

- **DEFECT_IMPACT:** Golden expects REVIEW_REQUIRED for every S3/S4 defect, even closed ones. The rules follow Doc 05 §4: S3/S4 are INFO and closed defects don't count. W6-02 D1 (Steve, 2026-12-17): the governing document wins; these goldens are recorded as wrong and stay failing.
