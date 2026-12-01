# Lesson 01: The deterministic core

**Covers:** W2-01 delivery model, W2-02 loader and validation, W2-03 traceability, W2-04 readiness rules v0
**Code:** `src/delivery_assurance/` · **Decisions:** [ADR 0001](../adr/0001-stack.md), [ADR 0002](../adr/0002-delivery-model.md)

The deterministic core is everything that answers a delivery question from data alone: what a requirement is, which tests cover it, what ran, what's broken, and whether a release can ship. It has no AI in it on purpose. Every later AI feature either feeds it (extraction, generated tests) or explains it (readiness summaries), and never replaces it.

## What was built and why

### 1. One internal model (W2-01, ADR 0002)

Each source project has its own shape (CSVs, Jira exports, Kanban boards). Core logic runs on one normalized model, and adapters translate each source into it at the boundary.

- Every row has an internal `id` plus `(project_id, external_id)`. Reports show only the external ID (`REQ-013`), because that's what people recognize.
- `trace_link` is a real table with foreign keys to requirement, AC (optional) and test, so coverage is a join and not string matching.
- **Provenance** on every loaded row: source file, row number and the original row as read (`source_payload`).
- **Origin** on ACs, tests and links: `HUMAN`, `AI_SUGGESTED` or `AI_APPROVED`, plus the model and prompt version for AI rows. Database CHECK constraints enforce these rules.

### 2. Load, validate, promote (W2-02)

`uv run rebuild-db` runs three stages in one transaction:

| Stage | Module | What it does |
|---|---|---|
| Staging | `staging.py` | Copies each CSV unchanged into all-text staging tables, fingerprinted by SHA-256 |
| Checks | `checks.py` | One SQL query per rule (duplicate IDs, missing fields, bad enums, dangling references). Problems go to `dq_issue` |
| Promote | `promote.py` | Copies only clean rows whose parents made it, parents first |

Every staging row ends up either in core or in `dq_issue`. Nothing disappears silently. Running it twice gives the same result.

### 3. Traceability (W2-03)

Plain SQL files in `sql/`, run through `run_sql()` in `traceability.py`:

| Query | Answers |
|---|---|
| `requirement_chain` | Requirement → AC → link → test, with every status |
| `requirement_evidence` | Runs and defects per linked test |
| `trace_upstream` | From a test or defect back up to its requirement and releases |
| `requirement_gaps` | In-scope requirements with no active test, per release |
| `ac_gaps` | Approved ACs with no active test; drafts listed apart |
| `test_hygiene` | Orphan tests, and non-active tests that still have active links |

`uv run coverage-report` prints them as Markdown.

### 4. Readiness rules v0 (W2-04)

`uv run readiness R26.10` returns a decision, its reasons and the row IDs behind each reason. Each rule is one SQL file in `sql/readiness/`, and Python only picks the worst impact.

| Rule | Impact | Source |
|---|---|---|
| Open S1 defect on an in-scope requirement | BLOCKED | Doc 05 §4 |
| Open S2 defect (no risk-acceptance data exists) | BLOCKED | Doc 05 §4 |
| Release-blocking or P0 requirement with no active test | BLOCKED | Doc 05 §2, §4 |
| Other P1 with no active test | REVIEW_REQUIRED | Doc 05 §4 |
| P0/P1 test whose latest run in this release isn't PASS | REVIEW_REQUIRED | Doc 05 §4 |
| Open S3/S4 defect | INFO (listed only) | |

All three reference releases come out BLOCKED.

## Decisions and the options considered

| Decision | Chosen | Alternative not taken | Why |
|---|---|---|---|
| Where decision logic lives (ADR 0001) | Hand-written SQL in `.sql` files | ORM queries in Python | The rules read like the policy, and a reviewer can run them directly |
| How joins treat missing links | `LEFT JOIN` | Inner `JOIN` | An inner join drops ACs with no test, which hides exactly the gaps the report exists to find |
| What "covered" means (D1) | At least one ACTIVE test on an ACTIVE link | Any linked test | A test still in review isn't verified coverage. Doc 05 §2: obsolete tests mustn't count as active coverage |
| Which ACs are gaps (D4) | Only APPROVED ACs; drafts listed as not ready | All ACs | A draft isn't agreed yet, so a missing test for it isn't a coverage failure |
| Decision states (R1) | BLOCKED / REVIEW_REQUIRED / READY | GO / CONDITIONAL / NO-GO | Matches the golden scenario vocabulary and Doc 05's "requires review" wording |
| Open S2 with no waiver data (R2) | BLOCKED | REVIEW_REQUIRED | Doc 05 says S2 blocks unless a risk acceptance exists. None is recorded, so assuming one would invent a waiver |
| Which defects count against a release (R4) | Any defect on a requirement in that release's scope | Only defects logged in that release | Risk follows the requirement. DEF-0040 and DEF-0085 were logged in R26.11 but sit on R26.10 requirements |
| Which run counts (R5) | The latest run in this release | The latest run anywhere | A pass in another release isn't evidence for this one |
| How rules are built (R6) | One SQL file per rule, with a shared output shape | One large query | Each rule maps to one policy sentence and can be tested and reviewed alone |

## Checked against the manual baseline

| Scenario | Hand answer (W1-03) | System | Difference |
|---|---|---|---|
| G-002 release-blocking gaps | REQ-065, REQ-117 | 8 requirements | The hand answer counted any linked test; the system counts only ACTIVE tests. Six requirements have tests that are all NEEDS_REVIEW |
| G-011 REQ-013 | No coverage, 2 draft ACs | Same; both ACs listed as NOT_READY | None |
| G-007 open S1 | NO-GO; none in R27.01 | DEF-0010 blocks R26.10; R27.01 has no open S1 | The system checks every release, not just one |

## Where to look in the code

- Model and constraints: `models.py`
- Rebuild pipeline: `rebuild.py` → `staging.py`, `checks.py`, `promote.py`
- Traceability queries: `sql/*.sql`, `traceability.py`, `report.py`
- Readiness rules: `sql/readiness/*.sql`, `readiness.py`
- Tests: `tests/test_traceability.py`, `tests/test_report.py`, `tests/test_readiness.py`

## Architect questions

Answer these in a session. The answers go into the week's journal.

1. Why must the readiness decision stay deterministic even after an LLM is added? What would break if Claude made the call instead of explaining it?
2. REQ-005 has two linked tests but still counts as a gap. Defend that to a product owner who says "but it has tests."
3. A requirement can be covered while some of its approved ACs have no test (REQ-003). Which number do you show a release manager, and why not a single coverage percentage?
4. R4 counts a defect against a release by its requirement's scope, not where it was logged. Give one case where that's right and one where it could mislead.
5. The rebuild puts every rejected row in `dq_issue` instead of dropping it. What would go wrong in the readiness decision if bad rows were silently skipped?
