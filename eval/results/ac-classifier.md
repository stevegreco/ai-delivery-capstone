# AC classifiers vs your labels (W3-03)

15 hand-labeled ACs from `eval/labels/ac_labels.csv`, 3 run(s) each. They follow 5 text patterns, 3 ACs each (some copies differ by one domain word), each under its own parent requirement.

## Agreement (all runs)

| Classifier | Agreement with you |
|---|---|
| Vague-word rule | 27/45 (60%) |
| Claude (`ac-classifier@v4`, claude-opus-5-5) | 37/45 (82%) |
| Decisions (`ac-label-decisions@v4`, gpt-6-luna) | 18/45 (40%) |

Claude cost for this run: $0.5756, logged in `llm_call` (ids 515–603).
Decisions cost for this run: $0.0020, logged in `llm_call` (ids 516–604).

## Confusion: Vague-word rule

| you \ rule | TESTABLE | AMBIGUOUS |
|---|---|---|
| TESTABLE | 0 | 9 |
| AMBIGUOUS | 0 | 27 |
| INCOMPLETE | 9 | 0 |

## Confusion: Claude

| you \ llm | TESTABLE | AMBIGUOUS | INCOMPLETE |
|---|---|---|---|
| TESTABLE | 9 | 0 | 0 |
| AMBIGUOUS | 8 | 19 | 0 |
| INCOMPLETE | 0 | 0 | 9 |

## Confusion: Decisions

| you \ dec | TESTABLE | AMBIGUOUS | INCOMPLETE |
|---|---|---|---|
| TESTABLE | 9 | 0 | 0 |
| AMBIGUOUS | 9 | 9 | 9 |
| INCOMPLETE | 6 | 3 | 0 |

## Stability: Claude

| AC | text # | labels across runs |
|---|---|---|
| AC-0073 | 1 | I, I, I |
| AC-0199 | 2 | I, I, I |
| AC-0416 | 3 | I, I, I |
| AC-0020 | 4 | T, T, T |
| AC-0141 | 4 | T, T, T |
| AC-0145 | 4 | A, T, T |
| AC-0193 | 5 | A, A, A |
| AC-0206 | 5 | A, A, A |
| AC-0409 | 5 | A, A, A |
| AC-0018 | 6 | T, T, T |
| AC-0103 | 6 | T, T, T |
| AC-0279 | 6 | T, T, T |
| AC-0132 | 7 | A, A, A |
| AC-0297 | 8 | A, A, A |
| AC-0385 | 9 | A, A, A |

- Same input, repeated (3 runs): 1 AC(s) flipped: AC-0145.
- Same text, different requirement: every shared text got the same majority label.

## Stability: Decisions

| AC | text # | labels across runs |
|---|---|---|
| AC-0073 | 1 | A, A, A |
| AC-0199 | 2 | T, T, T |
| AC-0416 | 3 | T, T, T |
| AC-0020 | 4 | T, T, T |
| AC-0141 | 4 | A, A, A |
| AC-0145 | 4 | T, T, T |
| AC-0193 | 5 | T, T, T |
| AC-0206 | 5 | A, A, A |
| AC-0409 | 5 | A, A, A |
| AC-0018 | 6 | T, T, T |
| AC-0103 | 6 | T, T, T |
| AC-0279 | 6 | T, T, T |
| AC-0132 | 7 | I, I, I |
| AC-0297 | 8 | I, I, I |
| AC-0385 | 9 | I, I, I |

- Same input, repeated (3 runs): no AC ever changed label.
- Same text, different requirement: text # 4, 5 got different majority labels.

## Disagreements: Claude

| AC | run | you | llm | why (llm) |
|---|---|---|---|---|
| AC-0020 | 1 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is a concrete state a tester can check as pass or fail. / The trigger 'a dependent service returns a transient error' can be simulated to set up the test. / 'Handles the failure' only frames the scenario and adds no extra condition; a stricter error-outcome check could be added, but its absence does not block a verdict. |
| AC-0141 | 1 | AMBIGUOUS | TESTABLE | The decisive outcome, 'without creating a duplicate business transaction', is observable: a tester can count refund transactions after the failure. / The trigger, 'a dependent service returns a transient error', can be set up by injecting such an error. / 'Handles the failure' only restates the purpose and adds no separate condition, so it does not make the AC ambiguous. |
| AC-0020 | 2 | AMBIGUOUS | TESTABLE | The trigger "a dependent service returns a transient error" is a concrete condition a tester can simulate during cart validation. / The outcome "without creating a duplicate business transaction" is observable: count the transactions recorded after the failure. / "handles the failure" only restates the AC's purpose and adds no separate condition to verify. |
| AC-0141 | 2 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is observable: a tester can count refund transactions after injecting a transient error. / 'handles the failure' only restates the AC's purpose and adds no separate condition, so it does not make the AC ambiguous. / 'a dependent service returns a transient error' is a trigger a tester can simulate with fault injection. |
| AC-0145 | 2 | AMBIGUOUS | TESTABLE | "without creating a duplicate business transaction" is an observable outcome: a tester can count refund records after the error and check that there is exactly one. / "handles the failure" only restates the AC's purpose and adds no separate condition, so it does not make the AC ambiguous. / "a dependent service returns a transient error" is a setup a tester can simulate, though naming the service and error would make the test more precise. |
| AC-0020 | 3 | AMBIGUOUS | TESTABLE | The outcome "without creating a duplicate business transaction" is observable: a tester can count transactions after the failure and get a pass or fail verdict. / The trigger "a dependent service returns a transient error" can be simulated during cart validation before payment, so the test can be set up. / "handles the failure" only restates the AC's purpose; the no-duplicate check is the condition that decides the verdict. |
| AC-0141 | 3 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is observable: a tester can count refund transactions after the transient error and see pass or fail. / The trigger 'a dependent service returns a transient error' can be set up by injecting a timeout or temporary failure from the downstream service. / 'handles the failure' only restates the AC's purpose and adds no separate condition, though it leaves the user-facing error response unspecified. |
| AC-0145 | 3 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is observable: after the transient error, a tester can count the refund transactions and check there is exactly one. / 'Handles the failure' only restates the AC's purpose and adds no separate condition, so it does not make the verdict ambiguous. / 'A dependent service returns a transient error' gives a setup a tester can inject, although the exact service and error type are not named. |

## Disagreements: Decisions

| AC | run | you | dec | why (dec) |
|---|---|---|---|---|
| AC-0073 | 1 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.15 / A 0.54 / I 0.31 |
| AC-0199 | 1 | INCOMPLETE | TESTABLE | probabilities: T 0.53 / A 0.27 / I 0.20 |
| AC-0416 | 1 | INCOMPLETE | TESTABLE | probabilities: T 0.50 / A 0.29 / I 0.21 |
| AC-0020 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.73 / A 0.13 / I 0.14 |
| AC-0145 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.56 / A 0.26 / I 0.18 |
| AC-0193 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.51 / A 0.31 / I 0.18 |
| AC-0132 | 1 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.05 / A 0.39 / I 0.56 |
| AC-0297 | 1 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.09 / A 0.43 / I 0.48 |
| AC-0385 | 1 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.08 / A 0.39 / I 0.53 |
| AC-0073 | 2 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.15 / A 0.54 / I 0.31 |
| AC-0199 | 2 | INCOMPLETE | TESTABLE | probabilities: T 0.53 / A 0.27 / I 0.20 |
| AC-0416 | 2 | INCOMPLETE | TESTABLE | probabilities: T 0.50 / A 0.29 / I 0.21 |
| AC-0020 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.73 / A 0.13 / I 0.14 |
| AC-0145 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.56 / A 0.26 / I 0.18 |
| AC-0193 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.51 / A 0.31 / I 0.18 |
| AC-0132 | 2 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.05 / A 0.39 / I 0.56 |
| AC-0297 | 2 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.09 / A 0.43 / I 0.48 |
| AC-0385 | 2 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.08 / A 0.39 / I 0.53 |
| AC-0073 | 3 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.15 / A 0.54 / I 0.31 |
| AC-0199 | 3 | INCOMPLETE | TESTABLE | probabilities: T 0.53 / A 0.27 / I 0.20 |
| AC-0416 | 3 | INCOMPLETE | TESTABLE | probabilities: T 0.50 / A 0.29 / I 0.21 |
| AC-0020 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.73 / A 0.13 / I 0.14 |
| AC-0145 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.56 / A 0.26 / I 0.18 |
| AC-0193 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.51 / A 0.31 / I 0.18 |
| AC-0132 | 3 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.05 / A 0.39 / I 0.56 |
| AC-0297 | 3 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.09 / A 0.43 / I 0.48 |
| AC-0385 | 3 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.08 / A 0.39 / I 0.53 |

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
