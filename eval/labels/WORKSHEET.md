# AC labeling worksheet (W3-02)

The 421 ACs in `acceptance_criteria.csv` reduce to 5 text patterns. This sheet lists 3 rows per pattern,
each from a different requirement, chosen at random (seed 42) by a throwaway script. Fill in the labels in
`ac_labels.csv`; this sheet is for reading only.

Labels: `TESTABLE`, `AMBIGUOUS`, `INCOMPLETE`. `unsure`: `yes` or blank.

## Pattern 1 (135 rows in the dataset)

> Given valid preconditions for <area>, when the user performs the scenario, then the requested business outcome is completed and a correlation identifier is recorded.

| AC | Exact text (if it differs) | Requirement |
|---|---|---|
| AC-0073 | Given valid preconditions for payments, when the user performs the scenario, then the requested business outcome is completed and a correlation identifier is recorded. | REQ-024: Authorize payment transaction - scenario 4. The platform shall support authorize payment transaction - scenario 4 while preserving deterministic business rules, clear error outcomes, and traceable state transitions. |
| AC-0199 | Given valid preconditions for identity, when the user performs the scenario, then the requested business outcome is completed and a correlation identifier is recorded. | REQ-064: Require step-up verification - scenario 9. The platform shall support require step-up verification - scenario 9 while preserving deterministic business rules, clear error outcomes, and traceable state transitions. |
| AC-0416 | Given valid preconditions for compliance, when the user performs the scenario, then the requested business outcome is completed and a correlation identifier is recorded. | REQ-134: Preserve immutable history - scenario 14. The audit & compliance capability shall enforce policy-driven security controls for scenario 14 and must fail closed when required evidence is unavailable. |

## Pattern 2 (135 rows in the dataset)

> When a dependent service returns a transient error, the capability handles the failure without creating a duplicate business transaction.

| AC | Exact text (if it differs) | Requirement |
|---|---|---|
| AC-0020 |  | REQ-006: Validate cart before payment - scenario 6. The platform shall support validate cart before payment - scenario 6 while preserving deterministic business rules, clear error outcomes, and traceable state transitions. |
| AC-0141 |  | REQ-044: Prevent duplicate refund - scenario 4. The platform shall support prevent duplicate refund - scenario 4 while preserving deterministic business rules, clear error outcomes, and traceable state transitions. |
| AC-0145 |  | REQ-045: Prevent duplicate refund - scenario 5. The refunds & returns capability shall satisfy measurable performance, resiliency, and operability expectations for scenario 5, including observable failure behavior. |

## Pattern 3 (92 rows in the dataset)

> The user receives a stable result code and an actionable message for a rejected or failed request.

| AC | Exact text (if it differs) | Requirement |
|---|---|---|
| AC-0193 |  | REQ-062: Require step-up verification - scenario 7. The identity & access capability shall preserve auditable evidence for scenario 7, including actor, timestamp, decision, and business correlation identifiers. |
| AC-0206 |  | REQ-066: Rate-limit failed login - scenario 11. The identity & access capability shall preserve auditable evidence for scenario 11, including actor, timestamp, decision, and business correlation identifiers. |
| AC-0409 |  | REQ-131: Retain audit evidence - scenario 11. The audit & compliance capability shall preserve auditable evidence for scenario 11, including actor, timestamp, decision, and business correlation identifiers. |

## Pattern 4 (48 rows in the dataset)

> The audit event contains requirement, release, actor, decision, and timestamp attributes sufficient for delivery assurance evidence.

| AC | Exact text (if it differs) | Requirement |
|---|---|---|
| AC-0018 |  | REQ-005: Persist cart across sessions - scenario 5. The checkout & cart capability shall enforce policy-driven security controls for scenario 5 and must fail closed when required evidence is unavailable. |
| AC-0103 |  | REQ-033: Capture payment after order validation - scenario 13. The payment authorization capability shall enforce policy-driven security controls for scenario 13 and must fail closed when required evidence is unavailable. |
| AC-0279 |  | REQ-090: Expose order status - scenario 15. The order management capability shall satisfy measurable performance, resiliency, and operability expectations for scenario 15, including observable failure behavior. |

## Pattern 5 (11 rows in the dataset)

> The response should be fast and user friendly for <area> operations.

| AC | Exact text (if it differs) | Requirement |
|---|---|---|
| AC-0132 | The response should be fast and user friendly for refunds operations. | REQ-041: Notify customer of refund state - scenario 1. The platform shall support notify customer of refund state - scenario 1 while preserving deterministic business rules, clear error outcomes, and traceable state transitions. |
| AC-0297 | The response should be fast and user friendly for notifications operations. | REQ-096: Suppress duplicate notifications - scenario 6. The platform shall support suppress duplicate notifications - scenario 6 while preserving deterministic business rules, clear error outcomes, and traceable state transitions. |
| AC-0385 | The response should be fast and user friendly for compliance operations. | REQ-122: Restrict sensitive data access - scenario 2. The platform shall support restrict sensitive data access - scenario 2 while preserving deterministic business rules, clear error outcomes, and traceable state transitions. |
