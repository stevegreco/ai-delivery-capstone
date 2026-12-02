# AC labeling guide (W3-02)

These labels are the answer key for the W3-03 AC quality classifier. They record whether
each acceptance criterion can be tested as written.

## What was labeled

The 421 rows in `acceptance_criteria.csv` reduce to 5 text templates (two of them vary
only by area name). The labeled set is 15 rows, 3 per template, each from a different
requirement, listed in `WORKSHEET.md`. The labels therefore cover 5 distinct judgments,
not 15. Repeated rows let W3-03 check whether the model labels identical text the same way.

## Context

Each AC was judged together with its parent requirement, not on its own text alone.

## Core test

Can a tester observe a pass or fail outcome without guessing what the AC means?

Functional ACs rarely have metrics. They have observable outcomes: a field is present,
a duplicate is not created, a code is returned. Performance ACs need a threshold to have
an observable outcome. Both kinds are judged by the same test.

## Labels

| Label | Meaning |
|---|---|
| `TESTABLE` | Every outcome that matters can be observed as pass or fail: a concrete state, value or threshold. |
| `AMBIGUOUS` | The AC names an outcome, but a key term is a placeholder or has no threshold, so two testers could reach different verdicts. |
| `INCOMPLETE` | The AC names no outcome to observe at all, or leaves out something a test cannot run without (which input, which actor, which error). |

## Borderline cases

- **Pattern 2** (transient error, no duplicate transaction) is `TESTABLE` but marked `unsure`:
  "handles the failure" is vague, while the core outcome (no duplicate) is observable.
- **Patterns 3 and 5** name an outcome without defining it ("stable", "actionable", "fast",
  "user friendly"), so both are `AMBIGUOUS`.
- **Pattern 4** lists concrete attributes, so it is `TESTABLE` even though it ends with a vague
  phrase ("sufficient for delivery assurance evidence") that adds nothing to test.
- No pattern in the set is `INCOMPLETE`, so W3-03 cannot measure agreement on that label.

## Revision history

The first version (commit `a8fbf8e`) defined the labels by *metrics* and labeled pattern 1
`TESTABLE` and pattern 4 `AMBIGUOUS`. After reviewing it with Claude, the labeler agreed that
functional ACs should be judged by observable outcomes, changed the definitions, and relabeled
patterns 1 and 4. The reasons on the revised rows were drafted by Claude and approved by the
labeler. Because the classifier in W3-03 is also Claude, agreement on patterns 1 and 4 is not
independent evidence of model quality.

## Columns

`acceptance_criterion_id`, `label`, `reason` (one sentence), `unsure` (`yes` or blank).
