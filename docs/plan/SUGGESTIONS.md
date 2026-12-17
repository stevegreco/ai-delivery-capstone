# Suggestions

Concerns about the requirements, gaps in the plan, and design changes worth considering. Triaged on Dec 17 against what is built: each item is **Applied**, **Applied in part**, **Dropped** or **Open**. Open items still need a decision; once each is decided it moves into an issue or is dropped, and this file goes away.

| # | Suggestion | Status | Where |
|---|---|---|---|
| S1 | The golden set is too small to rank models | Applied in part | Repeat runs (W3-03 `--repeat 3`); prompt tuning stopped once the 15 labels became training data. **Open:** no held-out set |
| S2 | The data is synthetic and possibly mislabeled | Applied | [data-profile.md](../notes/data-profile.md), [ADR 0005](../adr/0005-no-requirement-extraction.md). Say so in the defense |
| S3 | "Block unsupported claims" can't be fully met | Applied | W5-01: deterministic checks block, the judge flags, a person decides |
| S4 | There's no definition of a good generated test | Applied in part | See S7 |
| S5 | Add requirement extraction from documents | Dropped | W4-05, [ADR 0005](../adr/0005-no-requirement-extraction.md) |
| S6 | Add conflict detection between documents | Dropped | W5-05 |
| S7 | Strengthen the W5-03 exit test | Applied in part | Placeholder and measurability checks, the judge, golden-match verdicts (W8-05). **Open:** no rubric score or seeded spec violation |
| S8 | Protect the 8-week schedule | Applied | Replaced by the revisions in [ROADMAP.md](ROADMAP.md#revision-history) |
| S9 | Record where every link and artifact came from | Applied | W2-01 origin fields |
| S10 | Don't let coverage be gamed | Applied | Coverage counts only ACTIVE tests on ACTIVE links; readiness reports the latest run separately |
| S11 | Design against rubber-stamping | Applied in part | Evidence beside each draft; a note is required for flagged, edited or open-question drafts. **Open:** no batch cap or approval-rate tracking |
| S12 | Respect data classification | Open | Nothing limits which documents go to the provider |
| S13 | Treat source text as untrusted | Open | No injection cases; golden G-029 (AI_SAFETY) is still NOT_IMPLEMENTED |
| S14 | Expect generalization to force some core changes | Applied | Folded into W7-02 and W7-03 |
| S15 | Run the tests in CI | Open | The only workflow deploys the site |
| S16 | Enforce the read-only dataset with a guardrail | Open | A rule in AGENTS.md, not a deny rule or hook |
| S17 | Write each issue's plan down | Applied in part | Remaining issues have "Decide first" lines. **Open:** no fixed Plan section in PR descriptions |

## Open items

### S1 · No held-out evaluation set
Prompt changes were tuned and scored on the same 15 labeled ACs and 30 golden scenarios. A score on items the prompt was tuned on overstates quality. Hold back part of a set for the final evaluation, or report the W5-02 generated ACs as the held-out test.

### S7 · No quality score for generated tests
Checks catch placeholders and unsourced numbers, and golden matches are verified by a person, but nothing scores a test against a rubric (traceable to an AC, exact expected result, boundary values from the spec), and no seeded spec violation tests whether the generated tests would catch it.

### S11 · Rubber-stamping
A reviewer facing many drafts stops reading them. Cap how many drafts one sitting shows, and track approval and edit rates: a 100% approval rate is a warning sign.

### S12 · Data classification
`document_registry.csv` has a `classification` column. Decide which classifications may go to which provider, and enforce it in the LLM adapter.

### S13 · Untrusted source text
Requirements, tickets and PDFs can contain text that tells the model what to do. Keep source data apart from instructions in prompts, and add one or two injection cases, starting with golden G-029.

### S15 · Tests in CI
`tests/` runs only when someone remembers. Add a GitHub Actions workflow that runs `pytest` through `uv` on every PR and on pushes to `main`.

### S16 · A guardrail for the read-only dataset
Add a deny rule or `PreToolUse` hook in `.claude/settings.json` that blocks writes under `Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset/`, and consider the same for `.env`.

### S17 · A Plan section in each PR
Give every PR description a fixed Plan section: the approach, the riskiest step, and the options considered and rejected.
