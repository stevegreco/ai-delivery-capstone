# AC draft review (2026-12-17)

Delegated review of 26 waiting AI-drafted acceptance criteria in `ac_candidate`, recorded via `uv run review` under reviewer `Claude (delegated by Steve Greco)`. The delegated review left candidate 78 for Steve Greco, who approved it the same day.

**Limits of this review.** This is not an independent review. Claude models wrote, judged and classified the original drafts, and an agent proposed the triage list before another agent checked every cited `doc_chunk` passage and recorded the decisions. Edited text was rechecked only by the deterministic checks (non-empty citations, existing chunks and sourced numbers), not by the LLM judge or classifier.

## Summary

- **Approved as written:** 5 (candidates 80, 84, 92, 733, 735)
- **Edited, then approved:** 13 (candidates 79, 82, 83, 85, 86, 88, 89, 91, 95, 101, 102, 103, 734)
- **Rejected:** 8 (candidates 87, 90, 93, 94, 96, 98, 99, 100)
- **Left for Steve Greco, then approved by him:** 1 (candidate 78, `review_decision` #1555)
- **Total decisions written by the delegated reviewer:** 39 (`review_decision` rows #1516 to #1554: 18 approvals, 13 edits, 8 rejections)

All 19 newly approved ACs sit on in-scope requirements (`REQ-014`, `REQ-016`, `REQ-021`, `REQ-022`, `REQ-025`, `REQ-041`, `REQ-071`) and have no tests yet, so they will show as coverage gaps until tests are linked.

## Decisions

| Draft | Rewrites | Req | Decision | Resulting AC | One-line reason |
|---|---|---|---|---|---|
| 78 | AC-0044 | REQ-014 | Approve (Steve Greco) | AC-0044-G3 | Checkout p95 <= 800 ms matches DOC-06-T1; nothing links CR-027 (Platform NFR on REQ-114, R27.01) to REQ-014 (R26.10) |
| 79 | AC-0044 | REQ-014 | Edit, approve | AC-0044-G2 | Dropped unsupported "no order is created"; field guidance, association and error summary match DOC-01§2, DOC-04-T1 and DOC-04§4 |
| 80 | AC-0044 | REQ-014 | Approve | AC-0044-G1 | Accessible names, keyboard operability, visible focus, error association and accessibility scan match DOC-04§4 and DOC-04§5 |
| 82 | AC-0066 | REQ-021 | Edit, approve | AC-0066-G2 | Dropped unsourced authorization p95 latency placeholder; duplicate-submit outcome and single charge match DOC-02§2 and DOC-04-T1 |
| 83 | AC-0066 | REQ-021 | Edit, approve | AC-0066-G3 | Dropped decline-only "no processor internals" and subjective "or imply"; timeout rule and reconciliation match DOC-02§2 and DOC-04-T1 |
| 84 | AC-0077 | REQ-025 | Approve | AC-0077-G1 | Payment status p95 <= 500 ms excluding client network, reported as percentile, matches DOC-06-T1 and DOC-06§2 |
| 85 | AC-0077 | REQ-025 | Edit, approve | AC-0077-G2 | Dropped subjective "or imply"; timeout non-failure and retry-after-reconciliation match DOC-02§2, DOC-04-T1 and DOC-04§3 |
| 86 | AC-0077 | REQ-025 | Edit, approve | AC-0077-G3 | Dropped unsupported "associated with the payment action"; control accessibility checks match DOC-04§4 and DOC-04§5 |
| 87 | AC-0132 | REQ-041 | Reject | - | Blocked on unsourced number 95 and unfilled placeholder; no document defines a refund state latency target |
| 88 | AC-0132 | REQ-041 | Edit, approve | AC-0132-G1 | Dropped unsupported intermediate "accepted for processing" display rule and "or imply"; timeout rule and COMPLETED/FAILED states match DOC-02§1, DOC-02§3 and DOC-04-T1 |
| 89 | AC-0132 | REQ-041 | Edit, approve | AC-0132-G2 | Dropped unsupported "no second refund is created"; existing outcome and eligible-amount cap match DOC-02§3 and DOC-04-T1 |
| 90 | AC-0220 | REQ-071 | Reject | - | Unfilled percentile and latency target placeholders; no passage defines a login latency target or excludes client network |
| 91 | AC-0220 | REQ-071 | Edit, approve | AC-0220-G2 | Replaced attempt/window placeholders with throttled/locked state and dropped unsupported UI copy; 429/lock distinguishability matches DOC-03-T1, DOC-03§2 and DOC-03§4 |
| 92 | AC-0220 | REQ-071 | Approve | AC-0220-G1 | Programmatic form error association, accessible names, keyboard navigation and visible focus match DOC-04§4 and DOC-04§5 |
| 93 | AC-0042 | REQ-014 | Reject | - | No document defines promotion eligibility criteria for scenario 14, expected promotion outcome or correlation ID location |
| 94 | AC-0042 | REQ-014 | Reject | - | No document defines promotion eligibility criteria for scenario 14, ineligibility response or correlation ID location |
| 95 | AC-0043 | REQ-014 | Edit, approve | AC-0043-G2 | Dropped unfilled retry-limit placeholder and timeout-only telemetry; single business transaction on retry success matches DOC-06§3 |
| 96 | AC-0043 | REQ-014 | Reject | - | No document supplies a retry limit, recoverable business state name or dependency-outage error code |
| 98 | AC-0045 | REQ-014 | Reject | - | Cited figure DOC-01-F1 lists only delivery assurance sequence steps and defines no audit event fields or store |
| 99 | AC-0045 | REQ-014 | Reject | - | Cited figure DOC-01-F1 defines no audit event fields, error-outcome logging or error decision values |
| 100 | AC-0045 | REQ-014 | Reject | - | Blocked (NO_CITATION); no document defines audit event timestamp rules, clock tolerance or store |
| 101 | AC-0052 | REQ-016 | Edit, approve | AC-0052-G1 | Replaced field and code placeholders with invalid-field input and repeat stability; field guidance, keyboard-accessible summary and no internal details match DOC-02§4, DOC-04§2 and DOC-04-T1 |
| 102 | AC-0052 | REQ-016 | Edit, approve | AC-0052-G2 | Replaced code placeholder with stable/distinct result code and dropped "or imply"; timeout copy and retry-after-reconciliation match DOC-02§4 and DOC-04-T1 |
| 103 | AC-0052 | REQ-016 | Edit, approve | AC-0052-G3 | Removed code placeholder and dropped unsupported "no duplicated changes" on cart; distinct duplicate code and existing outcome match DOC-02§4 and DOC-04-T1 |
| 733 | AC-0069 | REQ-022 | Approve | AC-0069-G1 | Reconciling final payment state before a second attempt, returning the existing transaction and single charge match DOC-02§2 and DOC-06§3 |
| 734 | AC-0069 | REQ-022 | Edit, approve | AC-0069-G3 | Deviated from proposal: narrowed Given to dependency timeout, dropped retry limit and recoverable state, and changed "exactly one business transaction exists" to "no duplicate business transaction is created" to match DOC-06§3 |
| 735 | AC-0069 | REQ-022 | Approve | AC-0069-G2 | Not stating payment definitely failed before reconciliation, retry after reconciliation and no duplicate order/payment match DOC-02§2, DOC-04§3 and DOC-04-T1 |

## Deviation from the proposal

- **Candidate 734 (`AC-0069-G3`, `REQ-022`):** The proposal kept `"exactly one business transaction exists for the order's idempotency key after retries finish"`. Reading `DOC-06§3` ("Retries must be bounded and should not create duplicate business transactions. Dependency timeouts should produce observable telemetry and a recoverable business state.") showed two problems with `"exactly one"`. First, `Given` states only that a dependent service times out during authorization, never that a later retry succeeds (unlike candidate 95, which explicitly says the call succeeds on a later attempt). Second, if every retry times out, zero business transactions exist and two testers would disagree unless they assumed a retry succeeded. Changing that clause to `"no duplicate business transaction is created for the order's idempotency key after retries finish"` stays strictly inside `DOC-06§3` and gives the same verdict whether a retry succeeds or retries exhaust.

## Decided by Steve Greco

- **Candidate 78 (`AC-0044`, `REQ-014`):** The delegated review left this one in `DRAFT`. Steve Greco approved it as `AC-0044-G3` (`review_decision` #1555). It asserts the 800 ms checkout API p95 target from `DOC-06-T1`. `DOC-07-T1` lists `CR-027` as a Platform NFR p95 tightening with no new value, and `requirement_change` records `CR-027` as an `APPROVED` `NFR_CHANGE` on `REQ-114` for `R27.01`. Nothing links `CR-027` to checkout or to `REQ-014` (`R26.10`), so the approval takes the 800 ms target as current. Look again if `CR-027` is confirmed to cover checkout. The load mix still needs defining for test setup. Claude recommended the approval and drafted its note; the decision was Steve Greco's.

## Concerns found after the review

These six approvals still stand in the database because the app cannot withdraw an approval. Do not draft tests from these six ACs until the concerns below are settled.

1. **`AC-0077-G1` (draft 84, `REQ-025`).** Asserts payment status p95 latency <= 500 ms on `REQ-025`. `CR-021` is an `APPROVED` `NFR_CHANGE` on `REQ-025` for `R26.11` ("Tighten latency, resiliency, or observability target for release readiness.") with no new value. The 500 ms target may be out of date, so this draft should have been held.
2. **`AC-0069-G1` (draft 733, `REQ-022`).** Requires "exactly one authorization/charge" after a gateway timeout. If the first attempt never went through, there may be none. Draft 734 (`AC-0069-G3`) was corrected for the same problem; this one was not.
3. **`AC-0066-G3`, `AC-0077-G2`, `AC-0132-G1`, `AC-0052-G2` (drafts 83, 85, 88, 102).** Removing "or imply" during editing made these four ACs weaker than `DOC-04-T1` ("Do not imply transaction failed"). A vague message such as "something went wrong" could pass as written.
