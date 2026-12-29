# ADR 0005: No requirement extraction from the PDFs

- **Status:** Accepted (2026-12-03)
- **Date:** 2026-12-03
- **Decider:** Steve Greco
- **Issue:** W4-05 (out of scope since the Nov 24 scope change; this records why it stays out)
- **Builds on:** [ADR 0004](0004-chunking-and-retrieval.md) (chunking and retrieval)

## Context

W4-05 would use the LLM to extract requirements from the current PDFs, then reconcile them with `requirements.csv`: requirements in the documents but missing from the CSV, CSV rows with no document support, and disagreements between the two. In a real project this catches a backlog drifting away from its specifications.

After W4-01 and W4-02, the data could be checked before deciding. Every requirement cites a document and section. A deterministic check (`delivery_assurance.cited_sections`, recorded in the [data profile](https://github.com/stevegreco/ai-delivery-capstone/blob/capstone-one-app/docs/notes/data-profile.md#requirement-citations-vs-the-pdfs)) found:

| Cited section | Requirements |
|---|---:|
| Doesn't exist in that document | 77 |
| Exists, but holds only the repeated "Operational Guidance" boilerplate | 54 |
| Exists with text of its own (all the workflow-diagram section, not a feature requirement) | 4 |

The current PDFs contain 46 sentences with "must", "shall" or "should". The CSV holds 135 templated requirements ("…scenario 11…"). None of the 30 golden scenarios depends on extraction or reconciliation.

## Options considered

| Option | For | Against |
|---|---|---|
| **Build W4-05 as written**: LLM extraction + reconciliation report | Practice extracting structured data with citations; a real-world capability | The report would say "almost nothing in the CSV is supported", which describes how the dataset was generated, not a finding about delivery; paid LLM calls; days of work |
| **Keep it out; record the finding with a deterministic check** | The finding costs one query, no LLM; repeatable and tested | The drift check is never built or exercised |
| Build it later on Sets A–C (W7) | Their PDFs may contain real requirement text | Unknown until W7 onboards them |

## Decision

**W4-05 stays out of scope.** The cited-section finding is recorded by a deterministic check and a test instead.

The skills W4-05 would have practised are covered elsewhere: structured, validated LLM output in W3-03, and citations in W5-01.

## Consequences

- **Policy text is found by searching on the question, not by following a requirement's citation.** `source_section` can't be used to fetch the text behind a requirement, because it points at missing or boilerplate sections. Week 5's grounded answers will use hybrid search (ADR 0004) to find policy text, and cite the chunks they used.
- **`source_section` stays loaded** as data, and the requirement → document link is still shown in traceability, but nothing treats it as evidence.
- **Revisit in W7** if the Set A–C documents contain requirement statements of their own; the cited-section check can be run on them first, for free, before deciding.

## Amendment, 2026-12-29: a small extraction, without reconciliation (W8-24)

- **Status:** Draft, waiting for Steve's approval

**Context.** The brief lists requirement and entity extraction as required. The reason above still holds for the comparison: 131 of 135 requirements cite a section that is missing or holds only boilerplate.

**Decision (Steve, 2026-12-29).** Extract requirements, actors, rules and dependencies from the seven current documents, with a citation and a quote for each. Don't compare them with `requirements.csv`.

**Consequences.**
- The items are AI output in a file. They don't enter the delivery model, and coverage and readiness never read them.
- `requirements.csv` stays the only source of the project's requirements.
- The checks show that quotes and numbers come from the cited passage. Whether the items are right needs expected answers written by a person.
