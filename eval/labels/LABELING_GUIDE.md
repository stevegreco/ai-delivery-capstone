# AC labeling guide (W3-02)

These labels are the answer key for the W3-03 AC quality classifier. They record whether
each acceptance criterion can be tested as written.

## What was labeled

The 421 rows in `acceptance_criteria.csv` reduce to 5 text templates (two of them vary
only by area name). The labeled set is 15 rows, 3 per template, each from a different
requirement, listed in `WORKSHEET.md`. The labels therefore cover 5 distinct judgments,
not 15. Repeated rows let W3-03 check whether the model labels identical text the same way.

## Context

Each AC was judged together with its parent requirement. The requirement is used to
interpret the AC's terms (which area, which actor, which kind of error) and to decide
which outcomes matter (pattern 2: the requirement asks for clear error outcomes, so
"handles the failure" is an outcome that matters). An AC is not marked down for testing
something other than its requirement: an AC that tests the wrong thing can still be
testable. Relevance is a coverage question, handled when requirements without a fitting
AC are found (W5-02).

## Core test

Can a tester observe a pass or fail outcome without guessing what the AC means?

Functional ACs rarely have metrics. They have observable outcomes: a field is present,
a duplicate is not created, a code is returned. Performance ACs need a threshold to have
an observable outcome. Both kinds are judged by the same test.

### Outcomes and qualifiers

Judge each outcome the AC names, not the AC as a whole:

- **Every outcome that matters must be observable.** One observable check does not make
  the AC `TESTABLE` if another outcome it names cannot be observed (pattern 2: "no
  duplicate" is observable, "handles the failure" is not, so `AMBIGUOUS`).
- **A qualifier that sets a required property of an outcome is part of that outcome**, and
  must be observable too: a "stable" result code, an "actionable" message, a "fast"
  response (patterns 3 and 5, `AMBIGUOUS`).
- **A phrase that only says why the listed items exist adds no outcome** and does not
  change the label: "sufficient for delivery assurance evidence" (pattern 4, `TESTABLE`).

To tell the last two apart, ask: could a tester fail the AC on that phrase alone? A
result code that changes between calls fails "stable". Once the five attributes are
present, nothing is left to fail "sufficient for delivery assurance evidence" on.

## Labels

| Label | Meaning |
|---|---|
| `TESTABLE` | Every outcome that matters can be observed as pass or fail: a concrete state, value or threshold. |
| `AMBIGUOUS` | The AC names an outcome, but a key term is a placeholder or has no threshold, so two testers could reach different verdicts. |
| `INCOMPLETE` | The AC names no outcome to observe at all, or leaves out something a test cannot run without (which input, which actor, which error). |

### AMBIGUOUS or INCOMPLETE?

The two overlap when an AC has placeholders. Decide by what the tester cannot do:

- Cannot tell what to do or which input to use → `INCOMPLETE` (the test cannot be set up).
- Can run the test, but two testers could disagree on the verdict → `AMBIGUOUS`.

If both apply, `INCOMPLETE` wins: a test that cannot be set up never reaches a verdict.

## Borderline cases

- **Pattern 1** ("when the user performs the scenario") is `INCOMPLETE`: no action and no
  input are named, so by the tie-break rule a tester cannot set up the test, even though
  "a correlation identifier is recorded" is observable.
- **Pattern 2** (transient error, no duplicate transaction) is `AMBIGUOUS`: "handles the
  failure" is an outcome that matters but isn't defined. Only "no duplicate" is observable,
  and `TESTABLE` requires every outcome that matters to be observable.
- **Patterns 3 and 5** name an outcome without defining it ("stable", "actionable", "fast",
  "user friendly"), so both are `AMBIGUOUS`.
- **Pattern 4** lists concrete attributes, so it is `TESTABLE` even though it ends with a
  vague phrase that adds no separate outcome. None of its three parent requirements asks
  for audit events; per the Context section, that does not change the label.

## Revision history

The first version (commit `a8fbf8e`) defined the labels by *metrics* and labeled pattern 1
`TESTABLE` and pattern 4 `AMBIGUOUS`. After reviewing it with Claude, the labeler agreed that
functional ACs should be judged by observable outcomes, changed the definitions, and relabeled
patterns 1 and 4. The reasons on the revised rows were drafted by Claude and approved by the
labeler. Because the classifier in W3-03 is also Claude, agreement on patterns 1 and 4 is not
independent evidence of model quality.

**Second revision (2026-12-04, commit `1b2714b`).** After the side-by-side Claude and
OpenAI Decisions run, Claude reviewed the labels against these definitions. The labeler
agreed and relabeled pattern 1 `AMBIGUOUS` → `INCOMPLETE` and pattern 2 `TESTABLE` →
`AMBIGUOUS`, then added the tie-break rule and the Context clarification. Two things a
reader should know:

- The relabel happened **after** seeing model outputs. It was decided from the definitions,
  not from which model scored better, but it is not a blind labeling.
- Claude drafted the tie-break rule, the Context wording and the pattern 4 reason, and the
  labeler approved them. Agreement on patterns 1, 2 and 4 is therefore not independent
  evidence of model quality.

**Context fix (2026-12-08).** The second revision's Context wording said the requirement
was used *only* to interpret terms. That contradicted pattern 2's reason, which uses the
requirement to decide which outcomes matter, and putting it in the prompt (`ac-classifier@v2`)
turned pattern 2 to `TESTABLE`. The Context section now names both uses. Drafted by Claude
at the labeler's request.

**Third revision (2026-12-08).** No labels changed. The outcomes-and-qualifiers rule
states as one general rule what the borderline cases for patterns 2 to 5 already applied
case by case. Claude drafted it at the labeler's request, and the labeler approved it.

## Columns

`acceptance_criterion_id`, `label`, `reason` (one sentence), `unsure` (`yes` or blank).
