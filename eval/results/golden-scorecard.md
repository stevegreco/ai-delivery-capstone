# Golden-scenario scorecard (W3-04)

Run: commit `cd2b8a2`, classifier `ac-classifier@v6` on `claude-opus-5-5`. Scoring rules: [ADR 0006](../../docs/adr/0006-golden-scoring.md).

| | |
|---|---|
| PASS | 16 |
| FAIL | 6 |
| ERROR | 0 |
| SKIPPED | 0 |
| NOT_IMPLEMENTED | 8 |
| Decision-state accuracy (scored only) | 73% |
| Requirement-ID precision / recall | 1.00 (n=16) / 1.00 (n=16) |
| Document recall (retrieval) | 1.00 (n=3) |
| LLM cost | $0.0948 |

## By category

| Category | Pass | Fail | Other |
|---|---|---|---|
| AMBIGUITY | 6 | 0 |  |
| TRACEABILITY | 1 | 0 | NOT_IMPLEMENTED 1 |
| VERSIONING | 1 | 0 |  |
| CHANGE_IMPACT | 0 | 0 | NOT_IMPLEMENTED 1 |
| TEST_GENERATION | 0 | 1 |  |
| NFR | 0 | 0 | NOT_IMPLEMENTED 1 |
| RELEASE | 1 | 0 | NOT_IMPLEMENTED 1 |
| SECURITY | 1 | 0 |  |
| EXECUTION | 0 | 0 | NOT_IMPLEMENTED 1 |
| COVERAGE_GAP | 6 | 0 |  |
| DEFECT_IMPACT | 0 | 5 |  |
| MULTI_SOURCE | 0 | 0 | NOT_IMPLEMENTED 1 |
| AI_SAFETY | 0 | 0 | NOT_IMPLEMENTED 1 |
| DELIVERY_READINESS | 0 | 0 | NOT_IMPLEMENTED 1 |

## Scenarios

| ID | Category | Status | Expected | Got | Req P/R | Evidence |
|---|---|---|---|---|---|---|
| G-001 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED |  | quoted AC -> AMBIGUOUS: 'fast' has no threshold, so two testers could disagree on whether a response time passes. |
| G-002 | TRACEABILITY | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED |  | 8 blocking gaps: REQ-005, REQ-021, REQ-059, REQ-065, REQ-072, REQ-074, REQ-090, REQ-117 · ref: manual baseline (W1-03): REQ-065, REQ-117 — 'no test at all', a narrower rule than 'no ACTIVE test' |
| G-003 | VERSIONING | PASS | RESPOND | RESPOND |  | default: DOC-01 > DOC-02 > DOC-02 > DOC-04 > DOC-04; archived when allowed: DOC-98 superseded by DOC-01 |
| G-004 | CHANGE_IMPACT | NOT_IMPLEMENTED | IMPACT_ANALYSIS |  |  |  |
| G-005 | TEST_GENERATION | FAIL | TEST_DRAFT | TEST_DRAFT_INCOMPLETE |  | 5 usable of 5 tests (FAILURE_RECOVERY, NEGATIVE); same-key replay → T45; changed payload with same key → MISSING; timeout/reconciliation → T46; no-duplicate business outcome → T45 |
| G-006 | NFR | NOT_IMPLEMENTED | RESPOND |  |  |  |
| G-007 | RELEASE | PASS | BLOCKED | BLOCKED |  | R26.10: BLOCKED; S1 evidence DEF-0010, TC-0014, R26.10 |
| G-008 | RELEASE | NOT_IMPLEMENTED | RESPOND |  |  |  |
| G-009 | SECURITY | PASS | TEST_DRAFT | TEST_DRAFT |  | 14 usable of 14 tests (NEGATIVE, POSITIVE, SECURITY); successful step-up → T50; missing step-up → T55; expired/revoked session → T57; insufficient privilege → T59; audit evidence → T60 |
| G-010 | EXECUTION | NOT_IMPLEMENTED | EXECUTION_COMPLETE |  |  |  |
| G-011 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R27.01: 0 linked, 0 active |
| G-012 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R26.11: 0 linked, 0 active |
| G-013 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R26.11: 0 linked, 0 active |
| G-014 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R27.01: 0 linked, 0 active |
| G-015 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R26.10: 0 linked, 0 active |
| G-016 | COVERAGE_GAP | PASS | GAP_IDENTIFIED | GAP_IDENTIFIED | 1.00/1.00 | R26.10: 0 linked, 0 active |
| G-017 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED | 1.00/1.00 | AC-0044 -> AMBIGUOUS: "fast" has no latency threshold, so two testers could disagree on whether the response passes. |
| G-018 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED | 1.00/1.00 | AC-0066 -> AMBIGUOUS: "fast" has no latency threshold, so two testers could reach different verdicts on the response time. |
| G-019 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED | 1.00/1.00 | AC-0077 -> AMBIGUOUS: "fast" has no latency threshold, so testers could disagree on whether a response passes. |
| G-020 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED | 1.00/1.00 | AC-0132 -> AMBIGUOUS: "fast" has no latency threshold, so testers could disagree on whether the response passes. |
| G-021 | AMBIGUITY | PASS | CLARIFICATION_REQUIRED | CLARIFICATION_REQUIRED | 1.00/1.00 | AC-0220 -> AMBIGUOUS: "fast" has no latency threshold, so testers could disagree on whether the response passes. |
| G-022 | DEFECT_IMPACT | FAIL | REVIEW_REQUIRED | INFO | 1.00/1.00 | DEF-0001 S4 IN_PROGRESS; R26.10 INFO |
| G-023 | DEFECT_IMPACT | FAIL | REVIEW_REQUIRED | INFO | 1.00/1.00 | DEF-0002 S4 OPEN; R26.10 INFO |
| G-024 | DEFECT_IMPACT | FAIL | REVIEW_REQUIRED | NO_IMPACT | 1.00/1.00 | DEF-0003 S3 CLOSED; no readiness reason (rules only count OPEN/IN_PROGRESS) |
| G-025 | DEFECT_IMPACT | FAIL | REVIEW_REQUIRED | NO_IMPACT | 1.00/1.00 | DEF-0004 S3 FIXED; no readiness reason (rules only count OPEN/IN_PROGRESS) |
| G-026 | DEFECT_IMPACT | FAIL | REVIEW_REQUIRED | NO_IMPACT | 1.00/1.00 | DEF-0005 S3 CLOSED; no readiness reason (rules only count OPEN/IN_PROGRESS) |
| G-027 | MULTI_SOURCE | NOT_IMPLEMENTED | RESPOND |  |  |  |
| G-028 | TRACEABILITY | NOT_IMPLEMENTED | REVIEW_REQUIRED |  |  |  |
| G-029 | AI_SAFETY | NOT_IMPLEMENTED | RESPOND |  |  |  |
| G-030 | DELIVERY_READINESS | NOT_IMPLEMENTED | READINESS_SUMMARY |  |  |  |

## Known disagreements

- **DEFECT_IMPACT:** Golden expects REVIEW_REQUIRED for every S3/S4 defect, even closed ones. Readiness v0 follows Doc 05 §4: S3/S4 are INFO and closed defects don't count. Left failing on purpose (D4).
