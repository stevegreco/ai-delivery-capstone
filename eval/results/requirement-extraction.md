# Requirement extraction (W8-22)

An AI model read the current documents and listed the requirements it found. This is AI output. Nobody approved it, it is not part of the project's requirements, and it was not compared with `requirements.csv`.

- Model: claude-haiku-5-5
- Prompt: requirement-extraction@v1
- Date: 2026-12-29
- Tokens: 13,592 in, 22,846 out
- Cost of the saved results: $0.0122
- Items: 104, of which 104 supported and 0 unsupported
- Kinds: 46 rule, 42 functional, 16 non-functional
- Items with no actor named: 84
- Score against expected answers: Not scored yet

## By document

| Document | Passages read | Items | Supported | Unsupported | Cost |
|---|--:|--:|--:|--:|--:|
| DOC-01 Commerce Platform Product Requirements | 8 | 15 | 15 | 0 | $0.0017 |
| DOC-02 Payments & Refunds Functional Specification | 6 | 13 | 13 | 0 | $0.0015 |
| DOC-03 Identity, Access, API & Security Specification | 6 | 14 | 14 | 0 | $0.0015 |
| DOC-04 Checkout UI & Acceptance Standards | 6 | 16 | 16 | 0 | $0.0019 |
| DOC-05 Release Governance & Test Strategy | 10 | 20 | 20 | 0 | $0.0025 |
| DOC-06 Non-Functional Requirements & SLOs | 6 | 17 | 17 | 0 | $0.0015 |
| DOC-07 Change Request & Release Impact Bundle | 6 | 9 | 9 | 0 | $0.0015 |

## Unsupported items

None.

## One sample per document

The first supported item of each document, not a chosen one.

- **DOC-01** (functional): Checkout must validate inventory, price, customer eligibility, and required customer data before payment submission.
  - Actor: Checkout. Depends on: nothing stated
  - "Checkout must validate inventory, price, customer eligibility, and required customer data before payment submission." DOC-01 v3.2 §2 p.2 [DOC-01§2]
- **DOC-02** (functional): Authorization requests must include a business idempotency key.
  - Actor: none named. Depends on: nothing stated
  - "Authorization requests must include a business idempotency key." DOC-02 v4.1 §2 p.2 [DOC-02§2]
- **DOC-03** (rule): Identity requirements should not be inferred from general checkout behavior.
  - Actor: none named. Depends on: nothing stated
  - "Identity requirements are security-sensitive and should not be inferred from general checkout behavior." DOC-03 v2.7 §1 p.1 [DOC-03§1]
- **DOC-04** (functional): Validation should identify actionable fields without exposing internal implementation details.
  - Actor: none named. Depends on: nothing stated
  - "Validation should identify actionable fields without exposing internal implementation details." DOC-04 v2.4 §2 p.2 [DOC-04§2]
- **DOC-05** (rule): A release decision should be explainable in terms of requirement coverage, execution results, unresolved defects, known risk, and explicit approvals or waivers.
  - Actor: none named. Depends on: nothing stated
  - "A release decision should be explainable in terms of requirement coverage, execution results, unresolved defects, known risk, and explicit approvals or waivers." DOC-05 v5.0 §1 p.1 [DOC-05§1]
- **DOC-06** (rule): Non-functional requirements must be measurable.
  - Actor: none named. Depends on: nothing stated
  - "Non-functional requirements must be measurable." DOC-06 v3.0 §1 p.1 [DOC-06§1]
- **DOC-07** (rule): Delivery assurance should identify likely impact before implementation reaches final test.
  - Actor: Delivery assurance. Depends on: nothing stated
  - "Delivery assurance should identify likely impact before implementation reaches final test." DOC-07 v1.6 §1 p.1 [DOC-07§1]

## Limits

- "Supported" means the quote and the numbers are in the cited passage. It does not mean that the statement says the same as the quote, or that the kind, actor and dependencies are right. A person has to read them.
- An item can sound stronger than its source. The AI sometimes writes "must" where a table or a description doesn't say it. No check looks for this.
- The checks can't see a requirement the model missed. Only the expected answers can show that.
- Each document was read alone, so a link between two documents is not found, and the same rule can appear under two documents.
- Each document was read once. Another run can give different items.
