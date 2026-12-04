# AC classifiers vs your labels (W3-03)

15 hand-labeled ACs from `eval/labels/ac_labels.csv`, 3 run(s) each. They follow 5 text patterns, 3 ACs each (some copies differ by one domain word), each under its own parent requirement.

## Agreement (all runs)

| Classifier | Agreement with you |
|---|---|
| Vague-word rule | 27/45 (60%) |
| Claude (`ac-classifier@v3`, claude-opus-5-5) | 35/45 (78%) |
| Decisions (`ac-label-decisions@v3`, gpt-6-luna) | 15/45 (33%) |

Claude cost for this run: $0.6368, logged in `llm_call` (ids 411–499).
Decisions cost for this run: $0.0018, logged in `llm_call` (ids 412–500).

## Confusion: Vague-word rule

| you \ rule | TESTABLE | AMBIGUOUS |
|---|---|---|
| TESTABLE | 0 | 9 |
| AMBIGUOUS | 0 | 27 |
| INCOMPLETE | 9 | 0 |

## Confusion: Claude

| you \ llm | TESTABLE | AMBIGUOUS | INCOMPLETE |
|---|---|---|---|
| TESTABLE | 3 | 5 | 1 |
| AMBIGUOUS | 2 | 23 | 2 |
| INCOMPLETE | 0 | 0 | 9 |

## Confusion: Decisions

| you \ dec | TESTABLE | AMBIGUOUS |
|---|---|---|
| TESTABLE | 0 | 9 |
| AMBIGUOUS | 12 | 15 |
| INCOMPLETE | 0 | 9 |

## Stability: Claude

| AC | text # | labels across runs |
|---|---|---|
| AC-0073 | 1 | I, I, I |
| AC-0199 | 2 | I, I, I |
| AC-0416 | 3 | I, I, I |
| AC-0020 | 4 | A, T, T |
| AC-0141 | 4 | A, A, A |
| AC-0145 | 4 | A, A, A |
| AC-0193 | 5 | A, A, A |
| AC-0206 | 5 | A, A, A |
| AC-0409 | 5 | I, I, A |
| AC-0018 | 6 | A, A, T |
| AC-0103 | 6 | A, T, T |
| AC-0279 | 6 | A, A, I |
| AC-0132 | 7 | A, A, A |
| AC-0297 | 8 | A, A, A |
| AC-0385 | 9 | A, A, A |

- Same input, repeated (3 runs): 5 AC(s) flipped: AC-0020, AC-0409, AC-0018, AC-0103, AC-0279.
- Same text, different requirement: text # 4, 5, 6 got different majority labels.

## Stability: Decisions

| AC | text # | labels across runs |
|---|---|---|
| AC-0073 | 1 | A, A, A |
| AC-0199 | 2 | A, A, A |
| AC-0416 | 3 | A, A, A |
| AC-0020 | 4 | T, T, T |
| AC-0141 | 4 | A, A, A |
| AC-0145 | 4 | T, T, T |
| AC-0193 | 5 | T, T, T |
| AC-0206 | 5 | A, A, A |
| AC-0409 | 5 | T, T, T |
| AC-0018 | 6 | A, A, A |
| AC-0103 | 6 | A, A, A |
| AC-0279 | 6 | A, A, A |
| AC-0132 | 7 | A, A, A |
| AC-0297 | 8 | A, A, A |
| AC-0385 | 9 | A, A, A |

- Same input, repeated (3 runs): no AC ever changed label.
- Same text, different requirement: text # 4, 5 got different majority labels.

## Disagreements: Claude

| AC | run | you | llm | why (llm) |
|---|---|---|---|---|
| AC-0409 | 1 | AMBIGUOUS | INCOMPLETE | "a rejected or failed request" does not say which input or failure condition triggers the rejection, so the test cannot be set up, and no expected result code is given. / "stable" and "actionable" have no criteria, so two testers could disagree on the verdict even with a defined trigger. / The AC does not cover the parent requirement's outcome: preserved audit evidence with actor, timestamp, decision and business correlation identifiers. |
| AC-0018 | 1 | TESTABLE | AMBIGUOUS | The attributes 'requirement, release, actor, decision, and timestamp' can be checked for presence, so the AC names an observable outcome. / 'sufficient for delivery assurance evidence' has no defined criterion, so two testers could disagree on whether present attributes pass. / 'The audit event' does not say which action emits it, though the requirement implies the scenario 5 policy decision. |
| AC-0103 | 1 | TESTABLE | AMBIGUOUS | The AC names observable fields ("requirement, release, actor, decision, and timestamp attributes"), but "sufficient for delivery assurance evidence" adds a quality bar with no defined criteria, so testers could disagree on whether populated fields are sufficient. / "The audit event" does not say which payment authorization action in scenario 13 emits it, although the requirement context suggests the authorization decision. |
| AC-0279 | 1 | TESTABLE | AMBIGUOUS | The attributes 'requirement, release, actor, decision, and timestamp' can be checked for presence, but 'sufficient for delivery assurance evidence' sets no criterion, so testers could disagree on whether populated values pass. / 'The audit event' does not say which order-status action emits it, so testers may inspect different events. |
| AC-0020 | 2 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is a concrete state a tester can check after injecting a failure. / The trigger 'a dependent service returns a transient error' can be set up by fault injection, although the AC does not name which service or error. / 'Handles the failure' is vague, but the duplicate check alone gives a clear pass or fail verdict. |
| AC-0409 | 2 | AMBIGUOUS | INCOMPLETE | "a rejected or failed request" does not say which request in scenario 11 or what rejection/failure condition to trigger, so the test cannot be set up. / "a stable result code" names no expected code, and "actionable message" has no criterion, so even a run would leave the verdict open. / The AC never mentions the audit evidence (actor, timestamp, decision, correlation identifiers) that the parent requirement is about. |
| AC-0018 | 2 | TESTABLE | AMBIGUOUS | The five named attributes (requirement, release, actor, decision, timestamp) are observable, so an outcome exists. / 'sufficient for delivery assurance evidence' has no defined criterion, so two testers could disagree on whether populated fields pass. / 'The audit event' does not say which action produces it; the requirement suggests a scenario 5 policy decision in checkout & cart, but this is not stated. |
| AC-0279 | 2 | TESTABLE | AMBIGUOUS | The attributes "requirement, release, actor, decision, and timestamp" are concrete, so their presence can be checked. / "sufficient for delivery assurance evidence" has no defined criteria, so two testers could disagree on whether populated attributes are sufficient. / "The audit event" does not say which order status action emits it, which leaves the test trigger only implied. |
| AC-0020 | 3 | AMBIGUOUS | TESTABLE | "without creating a duplicate business transaction" is a concrete, observable outcome: after the failure, a tester can count transactions and find either one or more than one. / "When a dependent service returns a transient error" gives a trigger a tester can simulate, even though the service is not named. / "handles the failure" is loose, but the duplicate check alone gives a pass or fail verdict. |
| AC-0279 | 3 | TESTABLE | INCOMPLETE | "The audit event" does not say which action on order status triggers the event, so a tester cannot set up the test to produce it. / "sufficient for delivery assurance evidence" adds a subjective bar beyond the listed attributes (requirement, release, actor, decision, timestamp), so testers could disagree on the verdict even once an event is found. / The AC does not connect to the requirement's performance, resiliency and failure-behavior expectations for scenario 15, so the event to inspect is unclear. |

## Disagreements: Decisions

| AC | run | you | dec | why (dec) |
|---|---|---|---|---|
| AC-0073 | 1 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.08 / A 0.51 / I 0.41 |
| AC-0199 | 1 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.17 / A 0.57 / I 0.26 |
| AC-0416 | 1 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.40 / A 0.43 / I 0.17 |
| AC-0020 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.67 / A 0.24 / I 0.09 |
| AC-0145 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.59 / A 0.25 / I 0.16 |
| AC-0193 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.41 / A 0.39 / I 0.20 |
| AC-0409 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.48 / A 0.34 / I 0.18 |
| AC-0018 | 1 | TESTABLE | AMBIGUOUS | probabilities: T 0.33 / A 0.57 / I 0.10 |
| AC-0103 | 1 | TESTABLE | AMBIGUOUS | probabilities: T 0.34 / A 0.46 / I 0.20 |
| AC-0279 | 1 | TESTABLE | AMBIGUOUS | probabilities: T 0.26 / A 0.57 / I 0.17 |
| AC-0073 | 2 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.08 / A 0.51 / I 0.41 |
| AC-0199 | 2 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.17 / A 0.57 / I 0.26 |
| AC-0416 | 2 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.40 / A 0.43 / I 0.17 |
| AC-0020 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.67 / A 0.24 / I 0.09 |
| AC-0145 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.59 / A 0.25 / I 0.16 |
| AC-0193 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.41 / A 0.39 / I 0.20 |
| AC-0409 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.48 / A 0.34 / I 0.18 |
| AC-0018 | 2 | TESTABLE | AMBIGUOUS | probabilities: T 0.33 / A 0.57 / I 0.10 |
| AC-0103 | 2 | TESTABLE | AMBIGUOUS | probabilities: T 0.34 / A 0.46 / I 0.20 |
| AC-0279 | 2 | TESTABLE | AMBIGUOUS | probabilities: T 0.26 / A 0.57 / I 0.17 |
| AC-0073 | 3 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.08 / A 0.51 / I 0.41 |
| AC-0199 | 3 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.17 / A 0.57 / I 0.26 |
| AC-0416 | 3 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.40 / A 0.43 / I 0.17 |
| AC-0020 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.67 / A 0.24 / I 0.09 |
| AC-0145 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.59 / A 0.25 / I 0.16 |
| AC-0193 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.41 / A 0.39 / I 0.20 |
| AC-0409 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.48 / A 0.34 / I 0.18 |
| AC-0018 | 3 | TESTABLE | AMBIGUOUS | probabilities: T 0.33 / A 0.57 / I 0.10 |
| AC-0103 | 3 | TESTABLE | AMBIGUOUS | probabilities: T 0.34 / A 0.46 / I 0.20 |
| AC-0279 | 3 | TESTABLE | AMBIGUOUS | probabilities: T 0.26 / A 0.57 / I 0.17 |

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
