# AC labeling guide (W3-02)

These labels are the answer key for the W3-03 AC quality classifier. They record one
person's judgment of whether each acceptance criterion can be tested as written.

## What was labeled

The 421 rows in `acceptance_criteria.csv` reduce to 5 text templates (two of them vary
only by area name). The labeled set is 15 rows, 3 per template, each from a different
requirement, listed in `WORKSHEET.md`. The labels therefore cover 5 distinct judgments,
not 15. Repeated rows let W3-03 check whether the model labels identical text the same way.

## Context

Each AC was judged together with its parent requirement, not on its own text alone.

## Labels

| Label | Meaning |
|---|---|
| `TESTABLE` | Clear, testable metrics that can be measured. |
| `AMBIGUOUS` | Metrics are named, but nothing about them is measurable or clear. |
| `INCOMPLETE` | Measurable metrics are missing completely. |

## Borderline cases

- **Patterns 3 and 4** (stable result code and actionable message; audit event attributes)
  both name what is expected without saying what makes it acceptable. Both are `AMBIGUOUS`.
- **Pattern 5** ("fast and user friendly") is marked `unsure`. To a tester, "fast" is a
  matter of opinion, but it is technically measurable.

## Columns

`acceptance_criterion_id`, `label`, `reason` (one sentence), `unsure` (`yes` or blank).
