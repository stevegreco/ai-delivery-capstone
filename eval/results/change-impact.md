# Change impact: all changes

Source of truth: requirement_changes.csv. Actions come from a fixed table per change type and item type (sql/impact/impacted_items.sql). PROPOSED changes are forecasts: they show what's coming and make nothing stale.

- **Changes:** 45 (19 APPROVED, 10 IMPLEMENTING, 16 PROPOSED)
- **Actions:** 28 NEW_TEST_REQUIRED, 94 REGENERATE, 275 REVALIDATE, 42 NO_ACTION
- **Stale tests:** 53 (13 STALE_CHANGE, 42 STALE_VERSION)

## Doc 07 against the CSV

Doc 07's impact table (DOC-07-T1) names four changes. The CSV wins; a row that describes a different change is a data conflict.

| change_id | agrees | doc07 | csv | evidence |
|---|---|---|---|---|
| CR-011 | CONFLICT | API_CHANGE on checkout: new mandatory checkout field (Checkout API, UI, tests) | API_CHANGE on payments (REQ-036) | DOC-07-T1, CR-011, REQ-036 |
| CR-019 | CONFLICT | SECURITY_CHANGE on identity: stricter admin step-up (Identity/security) | NFR_CHANGE on compliance (REQ-128) | DOC-07-T1, CR-019, REQ-128 |
| CR-027 | yes | NFR_CHANGE on platform: p95 target tightened (Platform NFR) | NFR_CHANGE on platform (REQ-114) | DOC-07-T1, CR-027, REQ-114 |
| CR-034 | CONFLICT | RULE_CHANGE on refunds: refund rule change (Refunds, payment policy) | SECURITY_CHANGE on payments (REQ-029) | DOC-07-T1, CR-034, REQ-029 |

## Impact list

### CR-001 · NFR_CHANGE · APPROVED

Requirement: REQ-007 · target R27.01 · requested 2026-09-16  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0022 | APPROVED | REQ-007 | SECURITY |
| DIRECT | REVALIDATE | AC | AC-0023 | APPROVED | REQ-007 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0024 | DRAFT | REQ-007 | BUSINESS |
| DIRECT | REVALIDATE | DEFECT | DEF-0009 | OPEN | REQ-007 | S2: Checkout behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | TEST | TC-0012 | ACTIVE | REQ-007 | POSITIVE |
| DIRECT | NO_ACTION | STORY | US-007 | READY | REQ-007 | - |

Runs (evidence, no action of their own): EX-00033 PASS, EX-00034 PASS, EX-00035 FAIL, EX-00036 PASS

### CR-002 · SECURITY_CHANGE · PROPOSED · **forecast**

Requirement: REQ-079 · target R27.01 · requested 2026-10-05  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SECURITY_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SECURITY_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-079 | v1.3 | REQ-079 | effective 2026-07-19 |
| DIRECT | REVALIDATE | AC | AC-0242 | DRAFT | REQ-079 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0243 | APPROVED | REQ-079 | BUSINESS |
| DIRECT | REVALIDATE | AC | AC-0244 | APPROVED | REQ-079 | ERROR_HANDLING |
| DIRECT | REVALIDATE | DEFECT | DEF-0068 | OPEN | REQ-079 | S3: Orders behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | STORY | US-079 | IN_TEST | REQ-079 | - |
| DIRECT | REVALIDATE | TEST | TC-0107 | NEEDS_REVIEW | REQ-079 | POSITIVE |
| POSSIBLE | REVALIDATE | ENDPOINT | API-009 | POST /api/v2/orders | - | same domain (orders), auth OAuth2/JWT |
| POSSIBLE | REVALIDATE | ENDPOINT | API-010 | GET /api/v2/orders/{id} | - | same domain (orders), auth OAuth2/JWT |

Runs (evidence, no action of their own): EX-00324 PASS, EX-00325 PASS, EX-00326 FAIL

### CR-003 · SCOPE_CHANGE · APPROVED

Requirement: REQ-087 · target R26.11 · requested 2026-09-22  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SCOPE_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SCOPE_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-087 | v2.1 | REQ-087 | effective 2026-08-23 |
| DIRECT | REGENERATE | AC | AC-0267 | APPROVED | REQ-087 | ERROR_HANDLING |
| DIRECT | REGENERATE | AC | AC-0268 | DRAFT | REQ-087 | PERFORMANCE |
| DIRECT | REGENERATE | AC | AC-0269 | DRAFT | REQ-087 | BUSINESS |
| DIRECT | REGENERATE | STORY | US-087 | DONE | REQ-087 | - |
| DIRECT | REVALIDATE | DEFECT | DEF-0073 | IN_PROGRESS | REQ-087 | S2: Orders behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | TEST | TC-0116 | ACTIVE | REQ-087 | POSITIVE |

Runs (evidence, no action of their own): EX-00350 PASS, EX-00351 PASS, EX-00352 FAIL

### CR-004 · NFR_CHANGE · IMPLEMENTING

Requirement: REQ-055 · target R26.11 · requested 2026-09-30  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0175 | APPROVED | REQ-055 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0176 | DRAFT | REQ-055 | OBSERVABILITY |
| DIRECT | REVALIDATE | DEFECT | DEF-0054 | IN_PROGRESS | REQ-055 | S3: Refunds behavior does not match expected result during boundary scenario. |
| DIRECT | REVALIDATE | TEST | TC-0075 | ACTIVE | REQ-055 | POSITIVE |
| DIRECT | REVALIDATE | TEST | TC-0076 | ACTIVE | REQ-055 | BOUNDARY |
| DIRECT | NO_ACTION | STORY | US-055 | IN_TEST | REQ-055 | - |

Runs (evidence, no action of their own): EX-00222 PASS, EX-00223 PASS, EX-00224 PASS, EX-00225 PASS, EX-00226 PASS, EX-00227 NOT_RUN, EX-00228 FAIL

### CR-005 · SCOPE_CHANGE · APPROVED

Requirement: REQ-060 · target R26.11 · requested 2026-09-03  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SCOPE_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SCOPE_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-060 | v1.4 | REQ-060 | effective 2026-10-19 |
| DIRECT | REGENERATE | AC | AC-0186 | DRAFT | REQ-060 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0187 | APPROVED | REQ-060 | PERFORMANCE |
| DIRECT | REGENERATE | AC | AC-0188 | DRAFT | REQ-060 | BUSINESS |
| DIRECT | REGENERATE | STORY | US-060 | READY | REQ-060 | - |
| DIRECT | REVALIDATE | TEST | TC-0083 | ACTIVE | REQ-060 | POSITIVE |

Runs (evidence, no action of their own): EX-00245 PASS, EX-00246 PASS, EX-00247 PASS

### CR-006 · NFR_CHANGE · IMPLEMENTING

Requirement: REQ-121 · target R26.11 · requested 2026-09-03  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0380 | APPROVED | REQ-121 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0381 | DRAFT | REQ-121 | ERROR_HANDLING |
| DIRECT | REVALIDATE | AC | AC-0382 | DRAFT | REQ-121 | BUSINESS |
| DIRECT | REVALIDATE | TEST | TC-0164 | NEEDS_REVIEW | REQ-121 | POSITIVE |
| DIRECT | NO_ACTION | DEFECT | DEF-0099 | FIXED | REQ-121 | S3: Compliance behavior does not match expected result during positive scenario. |

Runs (evidence, no action of their own): EX-00507 FAIL, EX-00508 PASS, EX-00509 PASS, EX-00510 PASS

### CR-007 · RULE_CHANGE · APPROVED

Requirement: REQ-004 · target R26.11 · requested 2026-10-11  
Doc 07: DOC-07 v1.6 §3 p.3 [DOC-07§3]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-004 | v1.3 | REQ-004 | effective 2026-07-29 |
| DIRECT | REGENERATE | AC | AC-0011 | APPROVED | REQ-004 | PERFORMANCE |
| DIRECT | REGENERATE | AC | AC-0012 | APPROVED | REQ-004 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0013 | APPROVED | REQ-004 | SECURITY |
| DIRECT | REGENERATE | AC | AC-0014 | APPROVED | REQ-004 | SECURITY |
| DIRECT | REGENERATE | TEST | TC-0007 | ACTIVE | REQ-004 | POSITIVE |
| DIRECT | REGENERATE | TEST | TC-0008 | NEEDS_REVIEW | REQ-004 | NEGATIVE |
| DIRECT | REVALIDATE | STORY | US-004 | DONE | REQ-004 | - |
| DIRECT | NO_ACTION | DEFECT | DEF-0005 | CLOSED | REQ-004 | S3: Checkout behavior does not match expected result during negative scenario. |

Runs (evidence, no action of their own): EX-00018 PASS, EX-00019 PASS, EX-00020 PASS, EX-00021 PASS, EX-00022 PASS, EX-00023 FAIL

### CR-008 · NFR_CHANGE · PROPOSED · **forecast**

Requirement: REQ-117 · target R26.11 · requested 2026-09-11  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0365 | DRAFT | REQ-117 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0366 | APPROVED | REQ-117 | BUSINESS |
| DIRECT | REVALIDATE | AC | AC-0367 | APPROVED | REQ-117 | BUSINESS |
| DIRECT | REVALIDATE | AC | AC-0368 | APPROVED | REQ-117 | ERROR_HANDLING |

### CR-009 · NFR_CHANGE · PROPOSED · **forecast**

Requirement: REQ-128 · target R26.11 · requested 2026-10-10  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0399 | APPROVED | REQ-128 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0400 | APPROVED | REQ-128 | SECURITY |
| DIRECT | REVALIDATE | DEFECT | DEF-0110 | OPEN | REQ-128 | S4: Compliance behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | TEST | TC-0173 | ACTIVE | REQ-128 | POSITIVE |

Runs (evidence, no action of their own): EX-00540 PASS, EX-00541 FAIL

### CR-010 · API_CHANGE · APPROVED

Requirement: REQ-110 · target R27.01 · requested 2026-10-14  
Doc 07: DOC-07 v1.6 §2 p.2 [DOC-07§2]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REGENERATE | AC | AC-0342 | APPROVED | REQ-110 | SECURITY |
| DIRECT | REGENERATE | AC | AC-0343 | DRAFT | REQ-110 | PERFORMANCE |
| DIRECT | REGENERATE | AC | AC-0344 | APPROVED | REQ-110 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0345 | DRAFT | REQ-110 | ERROR_HANDLING |
| DIRECT | REGENERATE | TEST | TC-0149 | ACTIVE | REQ-110 | POSITIVE |
| DIRECT | REGENERATE | TEST | TC-0150 | ACTIVE | REQ-110 | BOUNDARY |
| DIRECT | REVALIDATE | DEFECT | DEF-0090 | OPEN | REQ-110 | S3: Platform behavior does not match expected result during boundary scenario. |
| DIRECT | REVALIDATE | STORY | US-110 | DONE | REQ-110 | - |
| DIRECT | NO_ACTION | DEFECT | DEF-0089 | FIXED | REQ-110 | S3: Platform behavior does not match expected result during boundary scenario. |
| POSSIBLE | REVALIDATE | TEST | TC-0142 | ACTIVE | REQ-106 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0143 | ACTIVE | REQ-106 | same domain (platform), BOUNDARY |
| POSSIBLE | REVALIDATE | TEST | TC-0144 | ACTIVE | REQ-107 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0145 | ACTIVE | REQ-108 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0146 | ACTIVE | REQ-108 | same domain (platform), SECURITY |
| POSSIBLE | REVALIDATE | TEST | TC-0147 | ACTIVE | REQ-109 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0148 | ACTIVE | REQ-109 | same domain (platform), NEGATIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0151 | ACTIVE | REQ-111 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0152 | NEEDS_REVIEW | REQ-111 | same domain (platform), SECURITY |
| POSSIBLE | REVALIDATE | TEST | TC-0153 | NEEDS_REVIEW | REQ-112 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0154 | ACTIVE | REQ-113 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0155 | ACTIVE | REQ-113 | same domain (platform), SECURITY |
| POSSIBLE | REVALIDATE | TEST | TC-0156 | ACTIVE | REQ-114 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0157 | NEEDS_REVIEW | REQ-115 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0158 | NEEDS_REVIEW | REQ-116 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0159 | ACTIVE | REQ-116 | same domain (platform), SECURITY |
| POSSIBLE | REVALIDATE | TEST | TC-0160 | ACTIVE | REQ-118 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0161 | ACTIVE | REQ-119 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0162 | NEEDS_REVIEW | REQ-120 | same domain (platform), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0163 | ACTIVE | REQ-120 | same domain (platform), NEGATIVE |

Runs (evidence, no action of their own): EX-00457 PASS, EX-00458 PASS, EX-00459 FAIL, EX-00460 FAIL, EX-00461 NOT_RUN, EX-00462 PASS

### CR-011 · API_CHANGE · IMPLEMENTING

Requirement: REQ-036 · target R26.11 · requested 2026-09-14  
Doc 07: DOC-07 v1.6 §2 p.2 [DOC-07§2]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REGENERATE | AC | AC-0111 | APPROVED | REQ-036 | ERROR_HANDLING |
| DIRECT | REGENERATE | AC | AC-0112 | DRAFT | REQ-036 | ERROR_HANDLING |
| DIRECT | REGENERATE | AC | AC-0113 | DRAFT | REQ-036 | SECURITY |
| DIRECT | REGENERATE | AC | AC-0114 | APPROVED | REQ-036 | PERFORMANCE |
| DIRECT | REGENERATE | TEST | TC-0051 | NEEDS_REVIEW | REQ-036 | POSITIVE |
| DIRECT | REGENERATE | TEST | TC-0052 | ACTIVE | REQ-036 | SECURITY |
| DIRECT | REVALIDATE | STORY | US-036 | DONE | REQ-036 | - |
| DIRECT | NO_ACTION | DEFECT | DEF-0035 | CLOSED | REQ-036 | S2: Payments behavior does not match expected result during positive scenario. |
| POSSIBLE | REVALIDATE | ENDPOINT | API-003 | POST /api/v2/payments/authorize | - | same domain (payments), auth OAuth2/JWT |
| POSSIBLE | REVALIDATE | ENDPOINT | API-004 | GET /api/v2/payments/{id} | - | same domain (payments), auth OAuth2/JWT |
| POSSIBLE | REVALIDATE | TEST | TC-0029 | NEEDS_REVIEW | REQ-021 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0030 | NEEDS_REVIEW | REQ-021 | same domain (payments), BOUNDARY |
| POSSIBLE | REVALIDATE | TEST | TC-0031 | ACTIVE | REQ-022 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0032 | ACTIVE | REQ-023 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0033 | NEEDS_REVIEW | REQ-023 | same domain (payments), NEGATIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0034 | ACTIVE | REQ-024 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0035 | ACTIVE | REQ-025 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0036 | ACTIVE | REQ-025 | same domain (payments), SECURITY |
| POSSIBLE | REVALIDATE | TEST | TC-0037 | ACTIVE | REQ-027 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0038 | ACTIVE | REQ-028 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0039 | NEEDS_REVIEW | REQ-029 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0040 | ACTIVE | REQ-030 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0041 | ACTIVE | REQ-030 | same domain (payments), BOUNDARY |
| POSSIBLE | REVALIDATE | TEST | TC-0042 | ACTIVE | REQ-031 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0043 | ACTIVE | REQ-031 | same domain (payments), BOUNDARY |
| POSSIBLE | REVALIDATE | TEST | TC-0044 | ACTIVE | REQ-032 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0045 | NEEDS_REVIEW | REQ-032 | same domain (payments), FAILURE_RECOVERY |
| POSSIBLE | REVALIDATE | TEST | TC-0046 | NEEDS_REVIEW | REQ-033 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0047 | ACTIVE | REQ-033 | same domain (payments), BOUNDARY |
| POSSIBLE | REVALIDATE | TEST | TC-0048 | ACTIVE | REQ-034 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0049 | NEEDS_REVIEW | REQ-034 | same domain (payments), NEGATIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0050 | ACTIVE | REQ-035 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0053 | NEEDS_REVIEW | REQ-037 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0054 | ACTIVE | REQ-037 | same domain (payments), FAILURE_RECOVERY |
| POSSIBLE | REVALIDATE | TEST | TC-0055 | ACTIVE | REQ-038 | same domain (payments), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0056 | ACTIVE | REQ-040 | same domain (payments), POSITIVE |

Runs (evidence, no action of their own): EX-00150 PASS, EX-00151 PASS, EX-00152 FAIL, EX-00153 PASS, EX-00154 PASS, EX-00155 PASS

### CR-012 · SCOPE_CHANGE · PROPOSED · **forecast**

Requirement: REQ-086 · target R27.01 · requested 2026-09-08  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SCOPE_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SCOPE_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-086 | v2.0 | REQ-086 | effective 2026-07-18 |
| DIRECT | REGENERATE | AC | AC-0265 | APPROVED | REQ-086 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0266 | APPROVED | REQ-086 | SECURITY |
| DIRECT | REGENERATE | STORY | US-086 | DONE | REQ-086 | - |
| DIRECT | REVALIDATE | TEST | TC-0114 | ACTIVE | REQ-086 | POSITIVE |
| DIRECT | REVALIDATE | TEST | TC-0115 | ACTIVE | REQ-086 | NEGATIVE |
| DIRECT | NO_ACTION | DEFECT | DEF-0072 | FIXED | REQ-086 | S3: Orders behavior does not match expected result during positive scenario. |

Runs (evidence, no action of their own): EX-00345 FAIL, EX-00346 PASS, EX-00347 PASS, EX-00348 PASS, EX-00349 PASS

### CR-013 · API_CHANGE · APPROVED

Requirement: REQ-044 · target R26.11 · requested 2026-10-06  
Doc 07: DOC-07 v1.6 §2 p.2 [DOC-07§2]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REGENERATE | AC | AC-0140 | DRAFT | REQ-044 | PERFORMANCE |
| DIRECT | REGENERATE | AC | AC-0141 | APPROVED | REQ-044 | ERROR_HANDLING |
| DIRECT | REGENERATE | AC | AC-0142 | APPROVED | REQ-044 | BUSINESS |
| DIRECT | REGENERATE | AC | AC-0143 | APPROVED | REQ-044 | PERFORMANCE |
| DIRECT | REGENERATE | TEST | TC-0062 | ACTIVE | REQ-044 | POSITIVE |
| DIRECT | REVALIDATE | STORY | US-044 | READY | REQ-044 | - |
| DIRECT | NO_ACTION | DEFECT | DEF-0045 | FIXED | REQ-044 | S3: Refunds behavior does not match expected result during positive scenario. |
| POSSIBLE | REVALIDATE | ENDPOINT | API-005 | POST /api/v2/refunds | - | same domain (refunds), auth OAuth2/JWT |
| POSSIBLE | REVALIDATE | ENDPOINT | API-006 | GET /api/v2/refunds/{id} | - | same domain (refunds), auth OAuth2/JWT |
| POSSIBLE | REVALIDATE | TEST | TC-0057 | ACTIVE | REQ-041 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0058 | ACTIVE | REQ-042 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0059 | ACTIVE | REQ-042 | same domain (refunds), BOUNDARY |
| POSSIBLE | REVALIDATE | TEST | TC-0060 | NEEDS_REVIEW | REQ-043 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0061 | ACTIVE | REQ-043 | same domain (refunds), NEGATIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0063 | ACTIVE | REQ-045 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0064 | ACTIVE | REQ-045 | same domain (refunds), NEGATIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0065 | ACTIVE | REQ-046 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0066 | ACTIVE | REQ-047 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0067 | NEEDS_REVIEW | REQ-048 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0068 | ACTIVE | REQ-049 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0069 | ACTIVE | REQ-050 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0070 | NEEDS_REVIEW | REQ-050 | same domain (refunds), SECURITY |
| POSSIBLE | REVALIDATE | TEST | TC-0071 | ACTIVE | REQ-051 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0072 | NEEDS_REVIEW | REQ-053 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0073 | ACTIVE | REQ-054 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0074 | ACTIVE | REQ-054 | same domain (refunds), BOUNDARY |
| POSSIBLE | REVALIDATE | TEST | TC-0075 | ACTIVE | REQ-055 | same domain (refunds), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0076 | ACTIVE | REQ-055 | same domain (refunds), BOUNDARY |

Runs (evidence, no action of their own): EX-00184 PASS, EX-00185 FAIL

### CR-014 · RULE_CHANGE · PROPOSED · **forecast**

Requirement: REQ-011 · target R27.01 · requested 2026-09-07  
Doc 07: DOC-07 v1.6 §3 p.3 [DOC-07§3]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-011 | v2.0 | REQ-011 | effective 2026-10-28 |
| DIRECT | REGENERATE | AC | AC-0033 | APPROVED | REQ-011 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0034 | DRAFT | REQ-011 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0035 | APPROVED | REQ-011 | ERROR_HANDLING |
| DIRECT | REGENERATE | AC | AC-0036 | DRAFT | REQ-011 | ERROR_HANDLING |
| DIRECT | REGENERATE | TEST | TC-0017 | ACTIVE | REQ-011 | POSITIVE |
| DIRECT | REGENERATE | TEST | TC-0018 | ACTIVE | REQ-011 | NEGATIVE |
| DIRECT | REVALIDATE | STORY | US-011 | IN_TEST | REQ-011 | - |

Runs (evidence, no action of their own): EX-00050 PASS, EX-00051 BLOCKED, EX-00052 PASS, EX-00053 PASS, EX-00054 BLOCKED, EX-00055 PASS, EX-00056 PASS

### CR-015 · SCOPE_CHANGE · PROPOSED · **forecast**

Requirement: REQ-125 · target R26.11 · requested 2026-09-01  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SCOPE_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SCOPE_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-125 | v1.4 | REQ-125 | effective 2026-09-18 |
| DIRECT | REGENERATE | AC | AC-0392 | DRAFT | REQ-125 | PERFORMANCE |
| DIRECT | REGENERATE | AC | AC-0393 | APPROVED | REQ-125 | SECURITY |
| DIRECT | REVALIDATE | TEST | TC-0169 | NEEDS_REVIEW | REQ-125 | POSITIVE |
| DIRECT | NO_ACTION | DEFECT | DEF-0105 | FIXED | REQ-125 | S3: Compliance behavior does not match expected result during positive scenario. |

Runs (evidence, no action of their own): EX-00525 BLOCKED, EX-00526 PASS, EX-00527 FAIL

### CR-016 · SECURITY_CHANGE · IMPLEMENTING

Requirement: REQ-073 · target R27.01 · requested 2026-10-15  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SECURITY_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SECURITY_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-073 | v2.7 | REQ-073 | effective 2026-07-01 |
| DIRECT | REVALIDATE | AC | AC-0224 | APPROVED | REQ-073 | BUSINESS |
| DIRECT | REVALIDATE | AC | AC-0225 | APPROVED | REQ-073 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0226 | APPROVED | REQ-073 | OBSERVABILITY |
| DIRECT | REVALIDATE | DEFECT | DEF-0062 | OPEN | REQ-073 | S3: Identity behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | DEFECT | DEF-0063 | IN_PROGRESS | REQ-073 | S4: Identity behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | STORY | US-073 | IN_TEST | REQ-073 | - |
| DIRECT | REVALIDATE | TEST | TC-0099 | ACTIVE | REQ-073 | POSITIVE |
| POSSIBLE | REVALIDATE | ENDPOINT | API-007 | POST /api/v2/auth/token | - | same domain (identity), auth Client + credential flow |
| POSSIBLE | REVALIDATE | ENDPOINT | API-008 | POST /api/v2/auth/step-up | - | same domain (identity), auth Client + credential flow |

Runs (evidence, no action of their own): EX-00295 PASS, EX-00296 BLOCKED, EX-00297 FAIL, EX-00298 FAIL

### CR-017 · RULE_CHANGE · IMPLEMENTING

Requirement: REQ-053 · target R27.01 · requested 2026-10-11  
Doc 07: DOC-07 v1.6 §3 p.3 [DOC-07§3]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-053 | v2.2 | REQ-053 | effective 2026-09-16 |
| DIRECT | REGENERATE | AC | AC-0168 | DRAFT | REQ-053 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0169 | DRAFT | REQ-053 | BUSINESS |
| DIRECT | REGENERATE | AC | AC-0170 | APPROVED | REQ-053 | BUSINESS |
| DIRECT | REGENERATE | TEST | TC-0072 | NEEDS_REVIEW | REQ-053 | POSITIVE |
| DIRECT | REVALIDATE | STORY | US-053 | IN_TEST | REQ-053 | - |

Runs (evidence, no action of their own): EX-00213 BLOCKED, EX-00214 PASS

### CR-018 · RULE_CHANGE · IMPLEMENTING

Requirement: REQ-106 · target R26.11 · requested 2026-09-12  
Doc 07: DOC-07 v1.6 §3 p.3 [DOC-07§3]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-106 | v1.0 | REQ-106 | effective 2026-08-04 |
| DIRECT | REGENERATE | AC | AC-0329 | DRAFT | REQ-106 | SECURITY |
| DIRECT | REGENERATE | AC | AC-0330 | DRAFT | REQ-106 | ERROR_HANDLING |
| DIRECT | REGENERATE | TEST | TC-0142 | ACTIVE | REQ-106 | POSITIVE |
| DIRECT | REGENERATE | TEST | TC-0143 | ACTIVE | REQ-106 | BOUNDARY |
| DIRECT | REVALIDATE | DEFECT | DEF-0087 | OPEN | REQ-106 | S3: Platform behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | STORY | US-106 | DONE | REQ-106 | - |

Runs (evidence, no action of their own): EX-00432 PASS, EX-00433 PASS, EX-00434 PASS, EX-00435 FAIL, EX-00436 PASS, EX-00437 PASS, EX-00438 NOT_RUN, EX-00439 PASS

### CR-019 · NFR_CHANGE · APPROVED

Requirement: REQ-128 · target R27.01 · requested 2026-09-06  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0399 | APPROVED | REQ-128 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0400 | APPROVED | REQ-128 | SECURITY |
| DIRECT | REVALIDATE | DEFECT | DEF-0110 | OPEN | REQ-128 | S4: Compliance behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | TEST | TC-0173 | ACTIVE | REQ-128 | POSITIVE |

Runs (evidence, no action of their own): EX-00540 PASS, EX-00541 FAIL

### CR-020 · NFR_CHANGE · PROPOSED · **forecast**

Requirement: REQ-002 · target R26.11 · requested 2026-09-16  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0003 | APPROVED | REQ-002 | SECURITY |
| DIRECT | REVALIDATE | AC | AC-0004 | APPROVED | REQ-002 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0005 | APPROVED | REQ-002 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0006 | APPROVED | REQ-002 | OBSERVABILITY |
| DIRECT | REVALIDATE | TEST | TC-0003 | ACTIVE | REQ-002 | POSITIVE |
| DIRECT | REVALIDATE | TEST | TC-0004 | NEEDS_REVIEW | REQ-002 | FAILURE_RECOVERY |
| DIRECT | NO_ACTION | DEFECT | DEF-0003 | CLOSED | REQ-002 | S3: Checkout behavior does not match expected result during positive scenario. |
| DIRECT | NO_ACTION | STORY | US-002 | DONE | REQ-002 | - |

Runs (evidence, no action of their own): EX-00007 FAIL, EX-00008 PASS, EX-00009 PASS, EX-00010 NOT_RUN, EX-00011 PASS

### CR-021 · NFR_CHANGE · APPROVED

Requirement: REQ-025 · target R26.11 · requested 2026-09-24  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0075 | APPROVED | REQ-025 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0076 | DRAFT | REQ-025 | ERROR_HANDLING |
| DIRECT | REVALIDATE | AC | AC-0077 | DRAFT | REQ-025 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0077-G1 | APPROVED | REQ-025 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0077-G2 | APPROVED | REQ-025 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0077-G3 | APPROVED | REQ-025 | OBSERVABILITY |
| DIRECT | REVALIDATE | TEST | TC-0035 | ACTIVE | REQ-025 | POSITIVE |
| DIRECT | REVALIDATE | TEST | TC-0036 | ACTIVE | REQ-025 | SECURITY |
| DIRECT | NO_ACTION | DEFECT | DEF-0024 | CLOSED | REQ-025 | S3: Payments behavior does not match expected result during positive scenario. |
| DIRECT | NO_ACTION | STORY | US-025 | DONE | REQ-025 | - |

Runs (evidence, no action of their own): EX-00102 NOT_RUN, EX-00103 PASS, EX-00104 FAIL, EX-00105 PASS, EX-00106 PASS, EX-00107 PASS

### CR-022 · SCOPE_CHANGE · PROPOSED · **forecast**

Requirement: REQ-071 · target R26.11 · requested 2026-09-13  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SCOPE_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SCOPE_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-071 | v2.5 | REQ-071 | effective 2026-08-21 |
| DIRECT | REGENERATE | AC | AC-0218 | APPROVED | REQ-071 | BUSINESS |
| DIRECT | REGENERATE | AC | AC-0219 | DRAFT | REQ-071 | SECURITY |
| DIRECT | REGENERATE | AC | AC-0220 | APPROVED | REQ-071 | SECURITY |
| DIRECT | REGENERATE | AC | AC-0220-G1 | APPROVED | REQ-071 | SECURITY |
| DIRECT | REGENERATE | AC | AC-0220-G2 | APPROVED | REQ-071 | SECURITY |
| DIRECT | REGENERATE | STORY | US-071 | IN_TEST | REQ-071 | - |
| DIRECT | REVALIDATE | TEST | TC-0095 | ACTIVE | REQ-071 | POSITIVE |
| DIRECT | REVALIDATE | TEST | TC-0096 | ACTIVE | REQ-071 | FAILURE_RECOVERY |

Runs (evidence, no action of their own): EX-00284 PASS, EX-00285 PASS, EX-00286 PASS, EX-00287 PASS, EX-00288 PASS, EX-00289 BLOCKED

### CR-023 · RULE_CHANGE · PROPOSED · **forecast**

Requirement: REQ-128 · target R26.11 · requested 2026-09-11  
Doc 07: DOC-07 v1.6 §3 p.3 [DOC-07§3]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-128 | v1.7 | REQ-128 | effective 2026-07-30 |
| DIRECT | REGENERATE | AC | AC-0399 | APPROVED | REQ-128 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0400 | APPROVED | REQ-128 | SECURITY |
| DIRECT | REGENERATE | TEST | TC-0173 | ACTIVE | REQ-128 | POSITIVE |
| DIRECT | REVALIDATE | DEFECT | DEF-0110 | OPEN | REQ-128 | S4: Compliance behavior does not match expected result during positive scenario. |

Runs (evidence, no action of their own): EX-00540 PASS, EX-00541 FAIL

### CR-024 · RULE_CHANGE · APPROVED

Requirement: REQ-073 · target R27.01 · requested 2026-09-28  
Doc 07: DOC-07 v1.6 §3 p.3 [DOC-07§3]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-073 | v2.7 | REQ-073 | effective 2026-07-01 |
| DIRECT | REGENERATE | AC | AC-0224 | APPROVED | REQ-073 | BUSINESS |
| DIRECT | REGENERATE | AC | AC-0225 | APPROVED | REQ-073 | PERFORMANCE |
| DIRECT | REGENERATE | AC | AC-0226 | APPROVED | REQ-073 | OBSERVABILITY |
| DIRECT | REGENERATE | TEST | TC-0099 | ACTIVE | REQ-073 | POSITIVE |
| DIRECT | REVALIDATE | DEFECT | DEF-0062 | OPEN | REQ-073 | S3: Identity behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | DEFECT | DEF-0063 | IN_PROGRESS | REQ-073 | S4: Identity behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | STORY | US-073 | IN_TEST | REQ-073 | - |

Runs (evidence, no action of their own): EX-00295 PASS, EX-00296 BLOCKED, EX-00297 FAIL, EX-00298 FAIL

### CR-025 · SCOPE_CHANGE · IMPLEMENTING

Requirement: REQ-117 · target R26.11 · requested 2026-09-07  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SCOPE_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SCOPE_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-117 | v2.1 | REQ-117 | effective 2026-09-14 |
| DIRECT | REGENERATE | AC | AC-0365 | DRAFT | REQ-117 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0366 | APPROVED | REQ-117 | BUSINESS |
| DIRECT | REGENERATE | AC | AC-0367 | APPROVED | REQ-117 | BUSINESS |
| DIRECT | REGENERATE | AC | AC-0368 | APPROVED | REQ-117 | ERROR_HANDLING |

### CR-026 · SCOPE_CHANGE · PROPOSED · **forecast**

Requirement: REQ-041 · target R26.11 · requested 2026-10-02  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SCOPE_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SCOPE_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-041 | v1.0 | REQ-041 | effective 2026-09-30 |
| DIRECT | REGENERATE | AC | AC-0130 | DRAFT | REQ-041 | BUSINESS |
| DIRECT | REGENERATE | AC | AC-0131 | DRAFT | REQ-041 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0132 | DRAFT | REQ-041 | SECURITY |
| DIRECT | REGENERATE | AC | AC-0132-G1 | APPROVED | REQ-041 | SECURITY |
| DIRECT | REGENERATE | AC | AC-0132-G2 | APPROVED | REQ-041 | SECURITY |
| DIRECT | REGENERATE | STORY | US-041 | DONE | REQ-041 | - |
| DIRECT | REVALIDATE | DEFECT | DEF-0041 | IN_PROGRESS | REQ-041 | S3: Refunds behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | DEFECT | DEF-0042 | IN_PROGRESS | REQ-041 | S2: Refunds behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | TEST | TC-0057 | ACTIVE | REQ-041 | POSITIVE |

Runs (evidence, no action of their own): EX-00170 FAIL, EX-00171 FAIL, EX-00172 PASS

### CR-027 · NFR_CHANGE · APPROVED

Requirement: REQ-114 · target R27.01 · requested 2026-10-08  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0355 | APPROVED | REQ-114 | BUSINESS |
| DIRECT | REVALIDATE | AC | AC-0356 | APPROVED | REQ-114 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0357 | APPROVED | REQ-114 | ERROR_HANDLING |
| DIRECT | REVALIDATE | AC | AC-0358 | APPROVED | REQ-114 | BUSINESS |
| DIRECT | REVALIDATE | TEST | TC-0156 | ACTIVE | REQ-114 | POSITIVE |

Runs (evidence, no action of their own): EX-00478 PASS, EX-00479 PASS, EX-00480 PASS

### CR-028 · RULE_CHANGE · PROPOSED · **forecast**

Requirement: REQ-084 · target R27.01 · requested 2026-09-08  
Doc 07: DOC-07 v1.6 §3 p.3 [DOC-07§3]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-084 | v1.8 | REQ-084 | effective 2026-08-01 |
| DIRECT | REGENERATE | AC | AC-0257 | APPROVED | REQ-084 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0258 | APPROVED | REQ-084 | BUSINESS |
| DIRECT | REGENERATE | AC | AC-0259 | APPROVED | REQ-084 | BUSINESS |
| DIRECT | REGENERATE | AC | AC-0260 | DRAFT | REQ-084 | ERROR_HANDLING |
| DIRECT | REGENERATE | TEST | TC-0112 | ACTIVE | REQ-084 | POSITIVE |
| DIRECT | REVALIDATE | DEFECT | DEF-0070 | OPEN | REQ-084 | S3: Orders behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | STORY | US-084 | DONE | REQ-084 | - |

Runs (evidence, no action of their own): EX-00340 BLOCKED, EX-00341 FAIL

### CR-029 · SECURITY_CHANGE · PROPOSED · **forecast**

Requirement: REQ-061 · target R27.01 · requested 2026-09-13  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SECURITY_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SECURITY_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-061 | v1.5 | REQ-061 | effective 2026-10-28 |
| DIRECT | REVALIDATE | AC | AC-0189 | DRAFT | REQ-061 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0190 | APPROVED | REQ-061 | ERROR_HANDLING |
| DIRECT | REVALIDATE | STORY | US-061 | DONE | REQ-061 | - |
| DIRECT | REVALIDATE | TEST | TC-0084 | ACTIVE | REQ-061 | POSITIVE |
| POSSIBLE | REVALIDATE | ENDPOINT | API-007 | POST /api/v2/auth/token | - | same domain (identity), auth Client + credential flow |
| POSSIBLE | REVALIDATE | ENDPOINT | API-008 | POST /api/v2/auth/step-up | - | same domain (identity), auth Client + credential flow |

Runs (evidence, no action of their own): EX-00248 NOT_RUN, EX-00249 PASS

### CR-030 · NFR_CHANGE · APPROVED

Requirement: REQ-121 · target R26.11 · requested 2026-10-02  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0380 | APPROVED | REQ-121 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0381 | DRAFT | REQ-121 | ERROR_HANDLING |
| DIRECT | REVALIDATE | AC | AC-0382 | DRAFT | REQ-121 | BUSINESS |
| DIRECT | REVALIDATE | TEST | TC-0164 | NEEDS_REVIEW | REQ-121 | POSITIVE |
| DIRECT | NO_ACTION | DEFECT | DEF-0099 | FIXED | REQ-121 | S3: Compliance behavior does not match expected result during positive scenario. |

Runs (evidence, no action of their own): EX-00507 FAIL, EX-00508 PASS, EX-00509 PASS, EX-00510 PASS

### CR-031 · NFR_CHANGE · APPROVED

Requirement: REQ-056 · target R26.11 · requested 2026-09-30  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0177 | APPROVED | REQ-056 | BUSINESS |
| DIRECT | REVALIDATE | AC | AC-0178 | APPROVED | REQ-056 | OBSERVABILITY |
| DIRECT | REVALIDATE | TEST | TC-0077 | NEEDS_REVIEW | REQ-056 | POSITIVE |
| DIRECT | NO_ACTION | STORY | US-056 | DONE | REQ-056 | - |

Runs (evidence, no action of their own): EX-00229 PASS, EX-00230 PASS

### CR-032 · SECURITY_CHANGE · APPROVED

Requirement: REQ-035 · target R27.01 · requested 2026-09-13  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SECURITY_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SECURITY_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-035 | v2.4 | REQ-035 | effective 2026-08-21 |
| DIRECT | REVALIDATE | AC | AC-0107 | DRAFT | REQ-035 | BUSINESS |
| DIRECT | REVALIDATE | AC | AC-0108 | DRAFT | REQ-035 | SECURITY |
| DIRECT | REVALIDATE | AC | AC-0109 | APPROVED | REQ-035 | ERROR_HANDLING |
| DIRECT | REVALIDATE | AC | AC-0110 | APPROVED | REQ-035 | SECURITY |
| DIRECT | REVALIDATE | DEFECT | DEF-0034 | IN_PROGRESS | REQ-035 | S4: Payments behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | STORY | US-035 | READY | REQ-035 | - |
| DIRECT | REVALIDATE | TEST | TC-0050 | ACTIVE | REQ-035 | POSITIVE |
| POSSIBLE | REVALIDATE | ENDPOINT | API-003 | POST /api/v2/payments/authorize | - | same domain (payments), auth OAuth2/JWT |
| POSSIBLE | REVALIDATE | ENDPOINT | API-004 | GET /api/v2/payments/{id} | - | same domain (payments), auth OAuth2/JWT |

Runs (evidence, no action of their own): EX-00148 BLOCKED, EX-00149 FAIL

### CR-033 · RULE_CHANGE · APPROVED

Requirement: REQ-086 · target R26.11 · requested 2026-09-03  
Doc 07: DOC-07 v1.6 §3 p.3 [DOC-07§3]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-086 | v2.0 | REQ-086 | effective 2026-07-18 |
| DIRECT | REGENERATE | AC | AC-0265 | APPROVED | REQ-086 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0266 | APPROVED | REQ-086 | SECURITY |
| DIRECT | REGENERATE | TEST | TC-0114 | ACTIVE | REQ-086 | POSITIVE |
| DIRECT | REGENERATE | TEST | TC-0115 | ACTIVE | REQ-086 | NEGATIVE |
| DIRECT | REVALIDATE | STORY | US-086 | DONE | REQ-086 | - |
| DIRECT | NO_ACTION | DEFECT | DEF-0072 | FIXED | REQ-086 | S3: Orders behavior does not match expected result during positive scenario. |

Runs (evidence, no action of their own): EX-00345 FAIL, EX-00346 PASS, EX-00347 PASS, EX-00348 PASS, EX-00349 PASS

### CR-034 · SECURITY_CHANGE · PROPOSED · **forecast**

Requirement: REQ-029 · target R27.01 · requested 2026-09-30  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SECURITY_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SECURITY_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-029 | v1.8 | REQ-029 | effective 2026-07-16 |
| DIRECT | REVALIDATE | AC | AC-0087 | APPROVED | REQ-029 | BUSINESS |
| DIRECT | REVALIDATE | AC | AC-0088 | DRAFT | REQ-029 | SECURITY |
| DIRECT | REVALIDATE | AC | AC-0089 | DRAFT | REQ-029 | SECURITY |
| DIRECT | REVALIDATE | STORY | US-029 | DONE | REQ-029 | - |
| DIRECT | REVALIDATE | TEST | TC-0039 | NEEDS_REVIEW | REQ-029 | POSITIVE |
| DIRECT | NO_ACTION | DEFECT | DEF-0026 | CLOSED | REQ-029 | S3: Payments behavior does not match expected result during positive scenario. |
| POSSIBLE | REVALIDATE | ENDPOINT | API-003 | POST /api/v2/payments/authorize | - | same domain (payments), auth OAuth2/JWT |
| POSSIBLE | REVALIDATE | ENDPOINT | API-004 | GET /api/v2/payments/{id} | - | same domain (payments), auth OAuth2/JWT |

Runs (evidence, no action of their own): EX-00116 PASS, EX-00117 PASS, EX-00118 PASS, EX-00119 FAIL

### CR-035 · API_CHANGE · IMPLEMENTING

Requirement: REQ-057 · target R26.11 · requested 2026-10-09  
Doc 07: DOC-07 v1.6 §2 p.2 [DOC-07§2]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REGENERATE | AC | AC-0179 | DRAFT | REQ-057 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0180 | APPROVED | REQ-057 | OBSERVABILITY |
| DIRECT | REGENERATE | TEST | TC-0078 | ACTIVE | REQ-057 | POSITIVE |
| DIRECT | REGENERATE | TEST | TC-0079 | NEEDS_REVIEW | REQ-057 | SECURITY |
| DIRECT | REVALIDATE | DEFECT | DEF-0055 | OPEN | REQ-057 | S3: Identity behavior does not match expected result during security scenario. |
| DIRECT | REVALIDATE | STORY | US-057 | IN_TEST | REQ-057 | - |
| POSSIBLE | REVALIDATE | ENDPOINT | API-007 | POST /api/v2/auth/token | - | same domain (identity), auth Client + credential flow |
| POSSIBLE | REVALIDATE | ENDPOINT | API-008 | POST /api/v2/auth/step-up | - | same domain (identity), auth Client + credential flow |
| POSSIBLE | REVALIDATE | TEST | TC-0077 | NEEDS_REVIEW | REQ-056 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0080 | ACTIVE | REQ-058 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0081 | NEEDS_REVIEW | REQ-059 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0082 | NEEDS_REVIEW | REQ-059 | same domain (identity), NEGATIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0083 | ACTIVE | REQ-060 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0084 | ACTIVE | REQ-061 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0085 | NEEDS_REVIEW | REQ-062 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0086 | ACTIVE | REQ-063 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0087 | ACTIVE | REQ-064 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0088 | NEEDS_REVIEW | REQ-064 | same domain (identity), FAILURE_RECOVERY |
| POSSIBLE | REVALIDATE | TEST | TC-0089 | ACTIVE | REQ-066 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0090 | ACTIVE | REQ-067 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0091 | NEEDS_REVIEW | REQ-068 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0092 | ACTIVE | REQ-069 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0093 | NEEDS_REVIEW | REQ-069 | same domain (identity), NEGATIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0094 | ACTIVE | REQ-070 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0095 | ACTIVE | REQ-071 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0096 | ACTIVE | REQ-071 | same domain (identity), FAILURE_RECOVERY |
| POSSIBLE | REVALIDATE | TEST | TC-0097 | NEEDS_REVIEW | REQ-072 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0098 | NEEDS_REVIEW | REQ-072 | same domain (identity), BOUNDARY |
| POSSIBLE | REVALIDATE | TEST | TC-0099 | ACTIVE | REQ-073 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0100 | NEEDS_REVIEW | REQ-074 | same domain (identity), POSITIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0101 | NEEDS_REVIEW | REQ-074 | same domain (identity), NEGATIVE |
| POSSIBLE | REVALIDATE | TEST | TC-0102 | ACTIVE | REQ-075 | same domain (identity), POSITIVE |

Runs (evidence, no action of their own): EX-00231 BLOCKED, EX-00232 PASS, EX-00233 PASS, EX-00234 PASS, EX-00235 FAIL, EX-00236 PASS

### CR-036 · NFR_CHANGE · PROPOSED · **forecast**

Requirement: REQ-044 · target R26.11 · requested 2026-10-06  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0140 | DRAFT | REQ-044 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0141 | APPROVED | REQ-044 | ERROR_HANDLING |
| DIRECT | REVALIDATE | AC | AC-0142 | APPROVED | REQ-044 | BUSINESS |
| DIRECT | REVALIDATE | AC | AC-0143 | APPROVED | REQ-044 | PERFORMANCE |
| DIRECT | REVALIDATE | TEST | TC-0062 | ACTIVE | REQ-044 | POSITIVE |
| DIRECT | NO_ACTION | DEFECT | DEF-0045 | FIXED | REQ-044 | S3: Refunds behavior does not match expected result during positive scenario. |
| DIRECT | NO_ACTION | STORY | US-044 | READY | REQ-044 | - |

Runs (evidence, no action of their own): EX-00184 PASS, EX-00185 FAIL

### CR-037 · SECURITY_CHANGE · APPROVED

Requirement: REQ-134 · target R27.01 · requested 2026-09-14  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SECURITY_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SECURITY_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-134 | v2.3 | REQ-134 | effective 2026-08-02 |
| DIRECT | REVALIDATE | AC | AC-0416 | APPROVED | REQ-134 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0417 | APPROVED | REQ-134 | SECURITY |
| DIRECT | REVALIDATE | AC | AC-0418 | APPROVED | REQ-134 | BUSINESS |
| DIRECT | REVALIDATE | TEST | TC-0180 | NEEDS_REVIEW | REQ-134 | POSITIVE |
| DIRECT | REVALIDATE | TEST | TC-0181 | ACTIVE | REQ-134 | FAILURE_RECOVERY |
| DIRECT | NO_ACTION | DEFECT | DEF-0112 | FIXED | REQ-134 | S3: Compliance behavior does not match expected result during positive scenario. |
| DIRECT | NO_ACTION | DEFECT | DEF-0113 | FIXED | REQ-134 | S4: Compliance behavior does not match expected result during failure_recovery scenario. |

Runs (evidence, no action of their own): EX-00559 FAIL, EX-00560 PASS, EX-00561 PASS, EX-00562 FAIL, EX-00563 PASS

### CR-038 · SECURITY_CHANGE · APPROVED

Requirement: REQ-004 · target R26.11 · requested 2026-09-16  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SECURITY_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SECURITY_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-004 | v1.3 | REQ-004 | effective 2026-07-29 |
| DIRECT | REVALIDATE | AC | AC-0011 | APPROVED | REQ-004 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0012 | APPROVED | REQ-004 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0013 | APPROVED | REQ-004 | SECURITY |
| DIRECT | REVALIDATE | AC | AC-0014 | APPROVED | REQ-004 | SECURITY |
| DIRECT | REVALIDATE | STORY | US-004 | DONE | REQ-004 | - |
| DIRECT | REVALIDATE | TEST | TC-0007 | ACTIVE | REQ-004 | POSITIVE |
| DIRECT | REVALIDATE | TEST | TC-0008 | NEEDS_REVIEW | REQ-004 | NEGATIVE |
| DIRECT | NO_ACTION | DEFECT | DEF-0005 | CLOSED | REQ-004 | S3: Checkout behavior does not match expected result during negative scenario. |
| POSSIBLE | REVALIDATE | ENDPOINT | API-001 | POST /api/v2/cart/validate | - | same domain (checkout), auth OAuth2/JWT |
| POSSIBLE | REVALIDATE | ENDPOINT | API-002 | POST /api/v2/checkout/submit | - | same domain (checkout), auth OAuth2/JWT |

Runs (evidence, no action of their own): EX-00018 PASS, EX-00019 PASS, EX-00020 PASS, EX-00021 PASS, EX-00022 PASS, EX-00023 FAIL

### CR-039 · NFR_CHANGE · APPROVED

Requirement: REQ-057 · target R26.11 · requested 2026-09-10  
Doc 07: DOC-07 v1.6 §4 p.4 [DOC-07§4]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | REVALIDATE | AC | AC-0179 | DRAFT | REQ-057 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0180 | APPROVED | REQ-057 | OBSERVABILITY |
| DIRECT | REVALIDATE | DEFECT | DEF-0055 | OPEN | REQ-057 | S3: Identity behavior does not match expected result during security scenario. |
| DIRECT | REVALIDATE | TEST | TC-0078 | ACTIVE | REQ-057 | POSITIVE |
| DIRECT | REVALIDATE | TEST | TC-0079 | NEEDS_REVIEW | REQ-057 | SECURITY |
| DIRECT | NO_ACTION | STORY | US-057 | IN_TEST | REQ-057 | - |

Runs (evidence, no action of their own): EX-00231 BLOCKED, EX-00232 PASS, EX-00233 PASS, EX-00234 PASS, EX-00235 FAIL, EX-00236 PASS

### CR-040 · SECURITY_CHANGE · APPROVED

Requirement: REQ-011 · target R26.11 · requested 2026-10-03  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SECURITY_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SECURITY_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-011 | v2.0 | REQ-011 | effective 2026-10-28 |
| DIRECT | REVALIDATE | AC | AC-0033 | APPROVED | REQ-011 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0034 | DRAFT | REQ-011 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0035 | APPROVED | REQ-011 | ERROR_HANDLING |
| DIRECT | REVALIDATE | AC | AC-0036 | DRAFT | REQ-011 | ERROR_HANDLING |
| DIRECT | REVALIDATE | STORY | US-011 | IN_TEST | REQ-011 | - |
| DIRECT | REVALIDATE | TEST | TC-0017 | ACTIVE | REQ-011 | POSITIVE |
| DIRECT | REVALIDATE | TEST | TC-0018 | ACTIVE | REQ-011 | NEGATIVE |
| POSSIBLE | REVALIDATE | ENDPOINT | API-001 | POST /api/v2/cart/validate | - | same domain (checkout), auth OAuth2/JWT |
| POSSIBLE | REVALIDATE | ENDPOINT | API-002 | POST /api/v2/checkout/submit | - | same domain (checkout), auth OAuth2/JWT |

Runs (evidence, no action of their own): EX-00050 PASS, EX-00051 BLOCKED, EX-00052 PASS, EX-00053 PASS, EX-00054 BLOCKED, EX-00055 PASS, EX-00056 PASS

### CR-041 · SECURITY_CHANGE · APPROVED

Requirement: REQ-101 · target R26.11 · requested 2026-10-15  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SECURITY_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SECURITY_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-101 | v2.0 | REQ-101 | effective 2026-09-12 |
| DIRECT | REVALIDATE | AC | AC-0314 | APPROVED | REQ-101 | SECURITY |
| DIRECT | REVALIDATE | AC | AC-0315 | APPROVED | REQ-101 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0316 | DRAFT | REQ-101 | PERFORMANCE |
| DIRECT | REVALIDATE | DEFECT | DEF-0085 | OPEN | REQ-101 | S2: Notifications behavior does not match expected result during security scenario. |
| DIRECT | REVALIDATE | STORY | US-101 | DONE | REQ-101 | - |
| DIRECT | REVALIDATE | TEST | TC-0137 | NEEDS_REVIEW | REQ-101 | POSITIVE |
| DIRECT | REVALIDATE | TEST | TC-0138 | ACTIVE | REQ-101 | SECURITY |
| POSSIBLE | REVALIDATE | ENDPOINT | API-011 | POST /api/v2/notifications | - | same domain (notifications), auth OAuth2/JWT |

Runs (evidence, no action of their own): EX-00415 PASS, EX-00416 PASS, EX-00417 PASS, EX-00418 BLOCKED, EX-00419 FAIL, EX-00420 PASS

### CR-042 · SCOPE_CHANGE · IMPLEMENTING

Requirement: REQ-062 · target R26.11 · requested 2026-10-06  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SCOPE_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SCOPE_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-062 | v1.6 | REQ-062 | effective 2026-10-09 |
| DIRECT | REGENERATE | AC | AC-0191 | APPROVED | REQ-062 | ERROR_HANDLING |
| DIRECT | REGENERATE | AC | AC-0192 | APPROVED | REQ-062 | SECURITY |
| DIRECT | REGENERATE | AC | AC-0193 | APPROVED | REQ-062 | OBSERVABILITY |
| DIRECT | REGENERATE | AC | AC-0194 | APPROVED | REQ-062 | BUSINESS |
| DIRECT | REGENERATE | STORY | US-062 | READY | REQ-062 | - |
| DIRECT | REVALIDATE | TEST | TC-0085 | NEEDS_REVIEW | REQ-062 | POSITIVE |
| DIRECT | NO_ACTION | DEFECT | DEF-0057 | CLOSED | REQ-062 | S3: Identity behavior does not match expected result during positive scenario. |

Runs (evidence, no action of their own): EX-00250 PASS, EX-00251 FAIL

### CR-043 · RULE_CHANGE · PROPOSED · **forecast**

Requirement: REQ-056 · target R27.01 · requested 2026-09-23  
Doc 07: DOC-07 v1.6 §3 p.3 [DOC-07§3]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-056 | v1.0 | REQ-056 | effective 2026-09-29 |
| DIRECT | REGENERATE | AC | AC-0177 | APPROVED | REQ-056 | BUSINESS |
| DIRECT | REGENERATE | AC | AC-0178 | APPROVED | REQ-056 | OBSERVABILITY |
| DIRECT | REGENERATE | TEST | TC-0077 | NEEDS_REVIEW | REQ-056 | POSITIVE |
| DIRECT | REVALIDATE | STORY | US-056 | DONE | REQ-056 | - |

Runs (evidence, no action of their own): EX-00229 PASS, EX-00230 PASS

### CR-044 · SECURITY_CHANGE · PROPOSED · **forecast**

Requirement: REQ-005 · target R27.01 · requested 2026-10-13  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SECURITY_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SECURITY_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-005 | v1.4 | REQ-005 | effective 2026-08-05 |
| DIRECT | REVALIDATE | AC | AC-0015 | APPROVED | REQ-005 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0016 | APPROVED | REQ-005 | PERFORMANCE |
| DIRECT | REVALIDATE | AC | AC-0017 | APPROVED | REQ-005 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0018 | DRAFT | REQ-005 | ERROR_HANDLING |
| DIRECT | REVALIDATE | STORY | US-005 | IN_TEST | REQ-005 | - |
| DIRECT | REVALIDATE | TEST | TC-0009 | NEEDS_REVIEW | REQ-005 | POSITIVE |
| DIRECT | REVALIDATE | TEST | TC-0010 | NEEDS_REVIEW | REQ-005 | SECURITY |
| DIRECT | NO_ACTION | DEFECT | DEF-0006 | FIXED | REQ-005 | S3: Checkout behavior does not match expected result during positive scenario. |
| POSSIBLE | REVALIDATE | ENDPOINT | API-001 | POST /api/v2/cart/validate | - | same domain (checkout), auth OAuth2/JWT |
| POSSIBLE | REVALIDATE | ENDPOINT | API-002 | POST /api/v2/checkout/submit | - | same domain (checkout), auth OAuth2/JWT |

Runs (evidence, no action of their own): EX-00024 FAIL, EX-00025 PASS, EX-00026 PASS, EX-00027 PASS, EX-00028 PASS, EX-00029 PASS

### CR-045 · SECURITY_CHANGE · IMPLEMENTING

Requirement: REQ-007 · target R26.11 · requested 2026-09-30  
Doc 07: DOC-07 §1 p.1 [DOC-07§1, general: no section for SECURITY_CHANGE]; DOC-07 §5 p.5 [DOC-07§5, general: no section for SECURITY_CHANGE]

| scope | action | item_type | item_id | item_status | requirement | detail |
|---|---|---|---|---|---|---|
| DIRECT | NEW_TEST_REQUIRED | REQUIREMENT | REQ-007 | v1.6 | REQ-007 | effective 2026-07-16 |
| DIRECT | REVALIDATE | AC | AC-0022 | APPROVED | REQ-007 | SECURITY |
| DIRECT | REVALIDATE | AC | AC-0023 | APPROVED | REQ-007 | OBSERVABILITY |
| DIRECT | REVALIDATE | AC | AC-0024 | DRAFT | REQ-007 | BUSINESS |
| DIRECT | REVALIDATE | DEFECT | DEF-0009 | OPEN | REQ-007 | S2: Checkout behavior does not match expected result during positive scenario. |
| DIRECT | REVALIDATE | STORY | US-007 | READY | REQ-007 | - |
| DIRECT | REVALIDATE | TEST | TC-0012 | ACTIVE | REQ-007 | POSITIVE |
| POSSIBLE | REVALIDATE | ENDPOINT | API-001 | POST /api/v2/cart/validate | - | same domain (checkout), auth OAuth2/JWT |
| POSSIBLE | REVALIDATE | ENDPOINT | API-002 | POST /api/v2/checkout/submit | - | same domain (checkout), auth OAuth2/JWT |

Runs (evidence, no action of their own): EX-00033 PASS, EX-00034 PASS, EX-00035 FAIL, EX-00036 PASS

## Stale tests

STALE_VERSION: the last PASS is older than the requirement's effective date. STALE_CHANGE: the last PASS is older than the latest approved or implementing change on the requirement. A PASS from any release counts.

| rule | test | requirement | detail | evidence |
|---|---|---|---|---|
| STALE_CHANGE | TC-0007 | REQ-004 | Last PASS EX-00018 on 2026-09-25 (R27.01) predates CR-007 (RULE_CHANGE, APPROVED, requested 2026-10-11) | TC-0007, EX-00018, REQ-004, CR-007 |
| STALE_CHANGE | TC-0072 | REQ-053 | Last PASS EX-00214 on 2026-09-12 (R27.01) predates CR-017 (RULE_CHANGE, IMPLEMENTING, requested 2026-10-11) | TC-0072, EX-00214, REQ-053, CR-017 |
| STALE_CHANGE | TC-0076 | REQ-055 | Last PASS EX-00226 on 2026-09-18 (R27.01) predates CR-004 (NFR_CHANGE, IMPLEMENTING, requested 2026-09-30) | TC-0076, EX-00226, REQ-055, CR-004 |
| STALE_CHANGE | TC-0077 | REQ-056 | Last PASS EX-00230 on 2026-09-25 (R26.10) predates CR-031 (NFR_CHANGE, APPROVED, requested 2026-09-30) | TC-0077, EX-00230, REQ-056, CR-031 |
| STALE_CHANGE | TC-0078 | REQ-057 | Last PASS EX-00232 on 2026-10-08 (R26.11) predates CR-035 (API_CHANGE, IMPLEMENTING, requested 2026-10-09) | TC-0078, EX-00232, REQ-057, CR-035 |
| STALE_CHANGE | TC-0079 | REQ-057 | Last PASS EX-00236 on 2026-09-22 (R26.10) predates CR-035 (API_CHANGE, IMPLEMENTING, requested 2026-10-09) | TC-0079, EX-00236, REQ-057, CR-035 |
| STALE_CHANGE | TC-0099 | REQ-073 | Last PASS EX-00295 on 2026-09-05 (R27.01) predates CR-016 (SECURITY_CHANGE, IMPLEMENTING, requested 2026-10-15) | TC-0099, EX-00295, REQ-073, CR-016 |
| STALE_CHANGE | TC-0137 | REQ-101 | Last PASS EX-00415 on 2026-10-04 (R26.10) predates CR-041 (SECURITY_CHANGE, APPROVED, requested 2026-10-15) | TC-0137, EX-00415, REQ-101, CR-041 |
| STALE_CHANGE | TC-0138 | REQ-101 | Last PASS EX-00420 on 2026-09-26 (R27.01) predates CR-041 (SECURITY_CHANGE, APPROVED, requested 2026-10-15) | TC-0138, EX-00420, REQ-101, CR-041 |
| STALE_CHANGE | TC-0149 | REQ-110 | Last PASS EX-00458 on 2026-10-04 (R26.10) predates CR-010 (API_CHANGE, APPROVED, requested 2026-10-14) | TC-0149, EX-00458, REQ-110, CR-010 |
| STALE_CHANGE | TC-0150 | REQ-110 | Last PASS EX-00462 on 2026-10-10 (R26.10) predates CR-010 (API_CHANGE, APPROVED, requested 2026-10-14) | TC-0150, EX-00462, REQ-110, CR-010 |
| STALE_CHANGE | TC-0164 | REQ-121 | Last PASS EX-00510 on 2026-09-26 (R26.10) predates CR-030 (NFR_CHANGE, APPROVED, requested 2026-10-02) | TC-0164, EX-00510, REQ-121, CR-030 |
| STALE_CHANGE | TC-0180 | REQ-134 | Last PASS EX-00560 on 2026-09-07 (R26.10) predates CR-037 (SECURITY_CHANGE, APPROVED, requested 2026-09-14) | TC-0180, EX-00560, REQ-134, CR-037 |
| STALE_VERSION | TC-0003 | REQ-002 | Last PASS EX-00008 on 2026-09-12 (R26.11) predates REQ-002 v1.1, effective 2026-09-14 | TC-0003, EX-00008, REQ-002 |
| STALE_VERSION | TC-0004 | REQ-002 | Last PASS EX-00011 on 2026-09-09 (R26.10) predates REQ-002 v1.1, effective 2026-09-14 | TC-0004, EX-00011, REQ-002 |
| STALE_VERSION | TC-0017 | REQ-011 | Last PASS EX-00050 on 2026-10-15 (R26.10) predates REQ-011 v2.0, effective 2026-10-28 | TC-0017, EX-00050, REQ-011 |
| STALE_VERSION | TC-0018 | REQ-011 | Last PASS EX-00056 on 2026-10-09 (R26.10) predates REQ-011 v2.0, effective 2026-10-28 | TC-0018, EX-00056, REQ-011 |
| STALE_VERSION | TC-0021 | REQ-015 | Last PASS EX-00063 on 2026-09-12 (R26.10) predates REQ-015 v2.4, effective 2026-10-22 | TC-0021, EX-00063, REQ-015 |
| STALE_VERSION | TC-0028 | REQ-020 | Last PASS EX-00086 on 2026-09-26 (R26.10) predates REQ-020 v2.9, effective 2026-10-22 | TC-0028, EX-00086, REQ-020 |
| STALE_VERSION | TC-0031 | REQ-022 | Last PASS EX-00093 on 2026-09-08 (R26.11) predates REQ-022 v1.1, effective 2026-10-25 | TC-0031, EX-00093, REQ-022 |
| STALE_VERSION | TC-0035 | REQ-025 | Last PASS EX-00103 on 2026-10-05 (R26.10) predates REQ-025 v1.4, effective 2026-10-21 | TC-0035, EX-00103, REQ-025 |
| STALE_VERSION | TC-0036 | REQ-025 | Last PASS EX-00105 on 2026-10-12 (R26.10) predates REQ-025 v1.4, effective 2026-10-21 | TC-0036, EX-00105, REQ-025 |
| STALE_VERSION | TC-0037 | REQ-027 | Last PASS EX-00110 on 2026-10-02 (R26.11) predates REQ-027 v1.6, effective 2026-10-20 | TC-0037, EX-00110, REQ-027 |
| STALE_VERSION | TC-0054 | REQ-037 | Last PASS EX-00161 on 2026-09-18 (R26.11) predates REQ-037 v2.6, effective 2026-10-12 | TC-0054, EX-00161, REQ-037 |
| STALE_VERSION | TC-0055 | REQ-038 | Last PASS EX-00163 on 2026-10-11 (R26.11) predates REQ-038 v2.7, effective 2026-10-17 | TC-0055, EX-00163, REQ-038 |
| STALE_VERSION | TC-0056 | REQ-040 | Last PASS EX-00167 on 2026-09-27 (R27.01) predates REQ-040 v2.9, effective 2026-10-09 | TC-0056, EX-00167, REQ-040 |
| STALE_VERSION | TC-0057 | REQ-041 | Last PASS EX-00172 on 2026-09-04 (R26.11) predates REQ-041 v1.0, effective 2026-09-30 | TC-0057, EX-00172, REQ-041 |
| STALE_VERSION | TC-0059 | REQ-042 | Last PASS EX-00176 on 2026-09-26 (R27.01) predates REQ-042 v1.1, effective 2026-10-03 | TC-0059, EX-00176, REQ-042 |
| STALE_VERSION | TC-0065 | REQ-046 | Last PASS EX-00191 on 2026-10-06 (R26.10) predates REQ-046 v1.5, effective 2026-10-28 | TC-0065, EX-00191, REQ-046 |
| STALE_VERSION | TC-0067 | REQ-048 | Last PASS EX-00199 on 2026-10-14 (R27.01) predates REQ-048 v1.7, effective 2026-10-28 | TC-0067, EX-00199, REQ-048 |
| STALE_VERSION | TC-0071 | REQ-051 | Last PASS EX-00212 on 2026-09-29 (R26.10) predates REQ-051 v2.0, effective 2026-10-12 | TC-0071, EX-00212, REQ-051 |
| STALE_VERSION | TC-0072 | REQ-053 | Last PASS EX-00214 on 2026-09-12 (R27.01) predates REQ-053 v2.2, effective 2026-09-16 | TC-0072, EX-00214, REQ-053 |
| STALE_VERSION | TC-0077 | REQ-056 | Last PASS EX-00230 on 2026-09-25 (R26.10) predates REQ-056 v1.0, effective 2026-09-29 | TC-0077, EX-00230, REQ-056 |
| STALE_VERSION | TC-0083 | REQ-060 | Last PASS EX-00246 on 2026-10-14 (R27.01) predates REQ-060 v1.4, effective 2026-10-19 | TC-0083, EX-00246, REQ-060 |
| STALE_VERSION | TC-0084 | REQ-061 | Last PASS EX-00249 on 2026-09-19 (R27.01) predates REQ-061 v1.5, effective 2026-10-28 | TC-0084, EX-00249, REQ-061 |
| STALE_VERSION | TC-0085 | REQ-062 | Last PASS EX-00250 on 2026-10-08 (R27.01) predates REQ-062 v1.6, effective 2026-10-09 | TC-0085, EX-00250, REQ-062 |
| STALE_VERSION | TC-0086 | REQ-063 | Last PASS EX-00253 on 2026-10-05 (R26.10) predates REQ-063 v1.7, effective 2026-10-13 | TC-0086, EX-00253, REQ-063 |
| STALE_VERSION | TC-0089 | REQ-066 | Last PASS EX-00261 on 2026-10-04 (R26.10) predates REQ-066 v2.0, effective 2026-10-21 | TC-0089, EX-00261, REQ-066 |
| STALE_VERSION | TC-0097 | REQ-072 | Last PASS EX-00290 on 2026-09-19 (R27.01) predates REQ-072 v2.6, effective 2026-10-04 | TC-0097, EX-00290, REQ-072 |
| STALE_VERSION | TC-0102 | REQ-075 | Last PASS EX-00308 on 2026-09-25 (R26.10) predates REQ-075 v2.9, effective 2026-10-10 | TC-0102, EX-00308, REQ-075 |
| STALE_VERSION | TC-0109 | REQ-081 | Last PASS EX-00331 on 2026-10-10 (R26.10) predates REQ-081 v1.5, effective 2026-10-11 | TC-0109, EX-00331, REQ-081 |
| STALE_VERSION | TC-0110 | REQ-082 | Last PASS EX-00335 on 2026-09-30 (R26.10) predates REQ-082 v1.6, effective 2026-10-23 | TC-0110, EX-00335, REQ-082 |
| STALE_VERSION | TC-0111 | REQ-083 | Last PASS EX-00338 on 2026-09-18 (R26.10) predates REQ-083 v1.7, effective 2026-10-25 | TC-0111, EX-00338, REQ-083 |
| STALE_VERSION | TC-0117 | REQ-088 | Last PASS EX-00353 on 2026-10-06 (R26.10) predates REQ-088 v2.2, effective 2026-10-15 | TC-0117, EX-00353, REQ-088 |
| STALE_VERSION | TC-0118 | REQ-089 | Last PASS EX-00357 on 2026-10-01 (R26.11) predates REQ-089 v2.3, effective 2026-10-21 | TC-0118, EX-00357, REQ-089 |
| STALE_VERSION | TC-0119 | REQ-090 | Last PASS EX-00360 on 2026-10-12 (R27.01) predates REQ-090 v2.4, effective 2026-10-23 | TC-0119, EX-00360, REQ-090 |
| STALE_VERSION | TC-0120 | REQ-090 | Last PASS EX-00363 on 2026-09-14 (R26.10) predates REQ-090 v2.4, effective 2026-10-23 | TC-0120, EX-00363, REQ-090 |
| STALE_VERSION | TC-0128 | REQ-096 | Last PASS EX-00385 on 2026-10-09 (R26.11) predates REQ-096 v1.5, effective 2026-10-15 | TC-0128, EX-00385, REQ-096 |
| STALE_VERSION | TC-0144 | REQ-107 | Last PASS EX-00441 on 2026-10-14 (R26.11) predates REQ-107 v1.1, effective 2026-10-18 | TC-0144, EX-00441, REQ-107 |
| STALE_VERSION | TC-0151 | REQ-111 | Last PASS EX-00463 on 2026-09-29 (R27.01) predates REQ-111 v1.5, effective 2026-10-06 | TC-0151, EX-00463, REQ-111 |
| STALE_VERSION | TC-0152 | REQ-111 | Last PASS EX-00467 on 2026-09-12 (R26.11) predates REQ-111 v1.5, effective 2026-10-06 | TC-0152, EX-00467, REQ-111 |
| STALE_VERSION | TC-0153 | REQ-112 | Last PASS EX-00471 on 2026-10-07 (R27.01) predates REQ-112 v1.6, effective 2026-10-10 | TC-0153, EX-00471, REQ-112 |
| STALE_VERSION | TC-0170 | REQ-126 | Last PASS EX-00531 on 2026-09-10 (R26.10) predates REQ-126 v1.5, effective 2026-09-23 | TC-0170, EX-00531, REQ-126 |
| STALE_VERSION | TC-0182 | REQ-135 | Last PASS EX-00566 on 2026-09-28 (R26.10) predates REQ-135 v2.4, effective 2026-10-06 | TC-0182, EX-00566, REQ-135 |
| STALE_VERSION | TC-0183 | REQ-135 | Last PASS EX-00568 on 2026-10-05 (R27.01) predates REQ-135 v2.4, effective 2026-10-06 | TC-0183, EX-00568, REQ-135 |
