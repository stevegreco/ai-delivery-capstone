# AC classifiers vs your labels (W3-03)

15 hand-labeled ACs from `eval/labels/ac_labels.csv`, 3 run(s) each. They follow 5 text patterns, 3 ACs each (some copies differ by one domain word), each under its own parent requirement.

## Agreement (all runs)

| Classifier | Agreement with you |
|---|---|
| Vague-word rule | 27/45 (60%) |
| Claude (`ac-classifier@v2`, claude-opus-5-5) | 29/45 (64%) |
| Decisions (`ac-label-decisions@v2`, gpt-6-luna) | 15/45 (33%) |

Claude cost for this run: $0.6353, logged in `llm_call` (ids 307–395).
Decisions cost for this run: $0.0020, logged in `llm_call` (ids 308–396).

## Confusion: Vague-word rule

| you \ rule | TESTABLE | AMBIGUOUS |
|---|---|---|
| TESTABLE | 0 | 9 |
| AMBIGUOUS | 0 | 27 |
| INCOMPLETE | 9 | 0 |

## Confusion: Claude

| you \ llm | TESTABLE | AMBIGUOUS | INCOMPLETE |
|---|---|---|---|
| TESTABLE | 4 | 5 | 0 |
| AMBIGUOUS | 8 | 19 | 0 |
| INCOMPLETE | 0 | 3 | 6 |

## Confusion: Decisions

| you \ dec | TESTABLE | AMBIGUOUS | INCOMPLETE |
|---|---|---|---|
| TESTABLE | 0 | 9 | 0 |
| AMBIGUOUS | 6 | 12 | 9 |
| INCOMPLETE | 3 | 3 | 3 |

## Stability: Claude

| AC | text # | labels across runs |
|---|---|---|
| AC-0073 | 1 | I, I, A |
| AC-0199 | 2 | I, I, I |
| AC-0416 | 3 | A, I, A |
| AC-0020 | 4 | T, T, T |
| AC-0141 | 4 | T, T, A |
| AC-0145 | 4 | T, T, T |
| AC-0193 | 5 | A, A, A |
| AC-0206 | 5 | A, A, A |
| AC-0409 | 5 | A, A, A |
| AC-0018 | 6 | A, A, T |
| AC-0103 | 6 | A, T, T |
| AC-0279 | 6 | T, A, A |
| AC-0132 | 7 | A, A, A |
| AC-0297 | 8 | A, A, A |
| AC-0385 | 9 | A, A, A |

- Same input, repeated (3 runs): 6 AC(s) flipped: AC-0073, AC-0416, AC-0141, AC-0018, AC-0103, AC-0279.
- Same text, different requirement: text # 6 got different majority labels.

## Stability: Decisions

| AC | text # | labels across runs |
|---|---|---|
| AC-0073 | 1 | A, A, A |
| AC-0199 | 2 | I, I, I |
| AC-0416 | 3 | T, T, T |
| AC-0020 | 4 | T, T, T |
| AC-0141 | 4 | A, A, A |
| AC-0145 | 4 | T, T, T |
| AC-0193 | 5 | A, A, A |
| AC-0206 | 5 | A, A, A |
| AC-0409 | 5 | A, A, A |
| AC-0018 | 6 | A, A, A |
| AC-0103 | 6 | A, A, A |
| AC-0279 | 6 | A, A, A |
| AC-0132 | 7 | I, I, I |
| AC-0297 | 8 | I, I, I |
| AC-0385 | 9 | I, I, I |

- Same input, repeated (3 runs): no AC ever changed label.
- Same text, different requirement: text # 4 got different majority labels.

## Disagreements: Claude

| AC | run | you | llm | why (llm) |
|---|---|---|---|---|
| AC-0416 | 1 | INCOMPLETE | AMBIGUOUS | "the requested business outcome is completed" is a placeholder: it names no concrete state or value, so two testers could reach different verdicts. / "valid preconditions for compliance" does not say which preconditions or evidence must hold, which leaves the setup open to interpretation. / "a correlation identifier is recorded" is observable, but it does not say where it is recorded, so it only partly settles the verdict. |
| AC-0020 | 1 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is observable: a tester can count transactions after the error and check there is exactly one or none. / The trigger 'a dependent service returns a transient error' can be simulated by fault injection during cart validation before payment. / 'handles the failure' is loose wording, but the decisive pass/fail check is the absence of a duplicate. |
| AC-0141 | 1 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is a concrete state: a tester can count the refund transactions after the error is injected. / The trigger 'a dependent service returns a transient error' can be set up by simulating a retryable failure from a downstream dependency during a refund. / 'handles the failure' is loose wording, but the pass/fail verdict rests on whether a duplicate exists, so two testers would reach the same verdict. |
| AC-0145 | 1 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' can be checked directly: count the refund transactions after the failure and expect exactly one. / 'A dependent service returns a transient error' is a concrete trigger a tester can inject, such as a timeout or a retryable error from any downstream dependency of the refund flow. / 'Handles the failure' is vague on its own, but the AC defines the pass condition as the absence of a duplicate. |
| AC-0018 | 1 | TESTABLE | AMBIGUOUS | The AC names five concrete attributes (requirement, release, actor, decision, timestamp), so their presence on the audit event can be checked. / 'sufficient for delivery assurance evidence' is a judgment with no stated criterion, so two testers could disagree on whether populated attributes meet the bar. |
| AC-0103 | 1 | TESTABLE | AMBIGUOUS | The five named attributes (requirement, release, actor, decision, timestamp) can be checked for presence, but 'sufficient for delivery assurance evidence' has no stated criterion, so testers could disagree on whether the values are adequate. / 'The audit event' does not say which action emits it; the requirement implies a scenario 13 payment authorization decision, but this is not stated in the AC. |
| AC-0020 | 2 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' can be checked directly by counting transactions after the failure. / The trigger 'a dependent service returns a transient error' can be set up by injecting a transient failure into a dependency of cart validation. / 'Handles the failure' is loose wording, but the pass/fail verdict rests on the no-duplicate check. |
| AC-0141 | 2 | AMBIGUOUS | TESTABLE | The trigger 'a dependent service returns a transient error' can be set up by injecting a transient failure during a refund. / The outcome 'without creating a duplicate business transaction' is observable: count the refund transactions after the failure and check there is exactly one or none. / 'handles the failure' is loose wording, but the pass/fail verdict rests on the concrete no-duplicate check. |
| AC-0145 | 2 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is a concrete, observable state: after the failure, a tester can count refund transactions and confirm there is only one. / The trigger 'a dependent service returns a transient error' can be set up by injecting a transient error into a dependency during a refund. The requirement places the test in the refunds & returns area. |
| AC-0018 | 2 | TESTABLE | AMBIGUOUS | The five named attributes (requirement, release, actor, decision, timestamp) can each be checked for presence in the event. / 'sufficient for delivery assurance evidence' adds a pass condition with no stated criterion, so testers could disagree on whether populated attributes are sufficient. / The AC also does not say which action produces 'the audit event', though the requirement suggests a scenario 5 security policy decision. |
| AC-0279 | 2 | TESTABLE | AMBIGUOUS | "contains requirement, release, actor, decision, and timestamp attributes" names observable fields a tester can check for presence. / "sufficient for delivery assurance evidence" has no stated criterion, so two testers could disagree on whether populated attributes pass. / "The audit event" does not say which order-status action produces it, which further weakens a consistent verdict. |
| AC-0073 | 3 | INCOMPLETE | AMBIGUOUS | 'the requested business outcome is completed' is a placeholder: it does not say which observable state (for example, authorization approved or status changed) counts as a pass. / 'valid preconditions for payments' and 'performs the scenario' are generic, though the requirement narrows the action to authorizing a payment transaction. / 'a correlation identifier is recorded' is observable but does not say where it is recorded, so testers could check different places. |
| AC-0416 | 3 | INCOMPLETE | AMBIGUOUS | "the requested business outcome is completed" is a placeholder: it never says which outcome or state shows completion, so two testers could give different verdicts. / "valid preconditions for compliance" and "performs the scenario" do not name the required evidence or the user action, which leaves room for different interpretations. / Only "a correlation identifier is recorded" is a concrete, observable outcome. |
| AC-0020 | 3 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is a concrete, observable state: after the transient error, a tester can count transactions and get a pass or fail verdict. / The trigger 'a dependent service returns a transient error' can be set up by simulating a transient failure from a dependency during cart validation before payment. / 'handles the failure' is loose wording, but the stated no-duplicate outcome is what decides the verdict. |
| AC-0145 | 3 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is a concrete state a tester can check by counting refund transactions after the error. / The trigger 'a dependent service returns a transient error' can be set up by injecting a transient failure. 'Handles the failure' is loose wording, but the pass or fail verdict rests on the duplicate check. |
| AC-0279 | 3 | TESTABLE | AMBIGUOUS | The attribute list 'requirement, release, actor, decision, and timestamp' gives a concrete presence check. / 'sufficient for delivery assurance evidence' has no defined criteria, so testers could disagree on whether populated values (format, completeness, non-empty) meet the bar. / 'the audit event' does not say which order-status action emits it, though the requirement context lets a tester infer it. |

## Disagreements: Decisions

| AC | run | you | dec | why (dec) |
|---|---|---|---|---|
| AC-0073 | 1 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.05 / A 0.65 / I 0.30 |
| AC-0416 | 1 | INCOMPLETE | TESTABLE | probabilities: T 0.43 / A 0.34 / I 0.23 |
| AC-0020 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.76 / A 0.17 / I 0.07 |
| AC-0145 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.50 / A 0.27 / I 0.23 |
| AC-0018 | 1 | TESTABLE | AMBIGUOUS | probabilities: T 0.44 / A 0.45 / I 0.11 |
| AC-0103 | 1 | TESTABLE | AMBIGUOUS | probabilities: T 0.28 / A 0.52 / I 0.20 |
| AC-0279 | 1 | TESTABLE | AMBIGUOUS | probabilities: T 0.28 / A 0.51 / I 0.21 |
| AC-0132 | 1 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.09 / A 0.29 / I 0.62 |
| AC-0297 | 1 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.11 / A 0.30 / I 0.59 |
| AC-0385 | 1 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.07 / A 0.28 / I 0.65 |
| AC-0073 | 2 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.05 / A 0.65 / I 0.30 |
| AC-0416 | 2 | INCOMPLETE | TESTABLE | probabilities: T 0.43 / A 0.34 / I 0.23 |
| AC-0020 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.76 / A 0.17 / I 0.07 |
| AC-0145 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.50 / A 0.27 / I 0.23 |
| AC-0018 | 2 | TESTABLE | AMBIGUOUS | probabilities: T 0.44 / A 0.45 / I 0.11 |
| AC-0103 | 2 | TESTABLE | AMBIGUOUS | probabilities: T 0.28 / A 0.52 / I 0.20 |
| AC-0279 | 2 | TESTABLE | AMBIGUOUS | probabilities: T 0.28 / A 0.51 / I 0.21 |
| AC-0132 | 2 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.09 / A 0.29 / I 0.62 |
| AC-0297 | 2 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.11 / A 0.30 / I 0.59 |
| AC-0385 | 2 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.07 / A 0.28 / I 0.65 |
| AC-0073 | 3 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.05 / A 0.65 / I 0.30 |
| AC-0416 | 3 | INCOMPLETE | TESTABLE | probabilities: T 0.43 / A 0.34 / I 0.23 |
| AC-0020 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.76 / A 0.17 / I 0.07 |
| AC-0145 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.50 / A 0.27 / I 0.23 |
| AC-0018 | 3 | TESTABLE | AMBIGUOUS | probabilities: T 0.44 / A 0.45 / I 0.11 |
| AC-0103 | 3 | TESTABLE | AMBIGUOUS | probabilities: T 0.28 / A 0.52 / I 0.20 |
| AC-0279 | 3 | TESTABLE | AMBIGUOUS | probabilities: T 0.28 / A 0.51 / I 0.21 |
| AC-0132 | 3 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.09 / A 0.29 / I 0.62 |
| AC-0297 | 3 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.11 / A 0.30 / I 0.59 |
| AC-0385 | 3 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.07 / A 0.28 / I 0.65 |

## Disagreements: Vague-word rule

| AC | run | you | rule | why (rule) |
|---|---|---|---|---|
| AC-0073 | 1 | INCOMPLETE | TESTABLE | no vague term |
| AC-0199 | 1 | INCOMPLETE | TESTABLE | no vague term |
| AC-0416 | 1 | INCOMPLETE | TESTABLE | no vague term |
| AC-0018 | 1 | TESTABLE | AMBIGUOUS | vague: sufficient |
| AC-0103 | 1 | TESTABLE | AMBIGUOUS | vague: sufficient |
| AC-0279 | 1 | TESTABLE | AMBIGUOUS | vague: sufficient |

## Caveats

- Claude helped shape the labels for patterns 1, 2 and 4 (reasons, the tie-break rule, a relabel after seeing model outputs; see the labeling guide's revision history), so Claude agreeing on those is not independent evidence.
- Decisions returns no reasons; its 'why' column is the label probabilities.
- 5 text patterns is a smoke test, not a benchmark.
