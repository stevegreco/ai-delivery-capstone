# AC classifiers vs your labels (W3-03)

15 hand-labeled ACs from `eval/labels/ac_labels.csv`, 3 run(s) each. They follow 5 text patterns, 3 ACs each (some copies differ by one domain word), each under its own parent requirement.

## Agreement (all runs)

| Classifier | Agreement with you |
|---|---|
| Vague-word rule | 27/45 (60%) |
| Claude (`ac-classifier@v5`, claude-opus-5-5) | 37/45 (82%) |
| Decisions (`ac-label-decisions@v5`, gpt-6-luna) | 24/45 (53%) |

Claude cost for this run: $0.5645, logged in `llm_call` (ids 619–707).
Decisions cost for this run: $0.0021, logged in `llm_call` (ids 620–708).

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

| you \ dec | TESTABLE | AMBIGUOUS |
|---|---|---|
| TESTABLE | 9 | 0 |
| AMBIGUOUS | 12 | 15 |
| INCOMPLETE | 0 | 9 |

## Stability: Claude

| AC | text # | labels across runs |
|---|---|---|
| AC-0073 | 1 | I, I, I |
| AC-0199 | 2 | I, I, I |
| AC-0416 | 3 | I, I, I |
| AC-0020 | 4 | T, T, T |
| AC-0141 | 4 | T, T, T |
| AC-0145 | 4 | T, T, A |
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
| AC-0199 | 2 | A, A, A |
| AC-0416 | 3 | A, A, A |
| AC-0020 | 4 | T, T, T |
| AC-0141 | 4 | A, A, A |
| AC-0145 | 4 | A, A, A |
| AC-0193 | 5 | T, T, T |
| AC-0206 | 5 | T, T, T |
| AC-0409 | 5 | T, T, T |
| AC-0018 | 6 | T, T, T |
| AC-0103 | 6 | T, T, T |
| AC-0279 | 6 | T, T, T |
| AC-0132 | 7 | A, A, A |
| AC-0297 | 8 | A, A, A |
| AC-0385 | 9 | A, A, A |

- Same input, repeated (3 runs): no AC ever changed label.
- Same text, different requirement: text # 4 got different majority labels.

## Disagreements: Claude

| AC | run | you | llm | why (llm) |
|---|---|---|---|---|
| AC-0020 | 1 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is a concrete state: a tester can count the transactions after the error and see pass or fail. / The trigger 'a dependent service returns a transient error' can be set up by injecting a transient failure into a dependency during cart validation. / 'handles the failure' describes what the system does and is backed by the observable no-duplicate check, so it does not block a verdict. |
| AC-0141 | 1 | AMBIGUOUS | TESTABLE | "without creating a duplicate business transaction" is a concrete, observable outcome: a tester can count refund transactions after the failure. / "When a dependent service returns a transient error" gives a trigger that can be set up by injecting a transient error. / "handles the failure" is vague, but it describes system behaviour, and the deciding check is the absence of a duplicate. |
| AC-0145 | 1 | AMBIGUOUS | TESTABLE | "without creating a duplicate business transaction" is a concrete, observable outcome: a tester can count the refund transactions after the failure. / "handles the failure" describes what the system does, so it counts as an outcome rather than a placeholder; the decisive check is the absence of a duplicate. / "a dependent service returns a transient error" is a setup a tester can reproduce by injecting a transient error from any dependency. |
| AC-0020 | 2 | AMBIGUOUS | TESTABLE | The trigger 'a dependent service returns a transient error' can be set up by simulating a temporary dependency failure during cart validation. / The outcome 'without creating a duplicate business transaction' is a concrete state that can be checked by counting transactions after the failure. / 'handles the failure' describes what the system does, and the AC narrows it with the observable no-duplicate check, so it does not make the AC ambiguous. |
| AC-0141 | 2 | AMBIGUOUS | TESTABLE | The outcome 'without creating a duplicate business transaction' is directly observable: after the failure, a tester counts the refund transactions and checks that there is exactly one. / 'handles the failure' describes what the system does, so it counts as an outcome rather than a placeholder, and the duplicate check gives the pass/fail verdict. / The trigger 'a dependent service returns a transient error' can be set up by injecting a retryable error from a downstream dependency. |
| AC-0145 | 2 | AMBIGUOUS | TESTABLE | "without creating a duplicate business transaction" is a concrete, observable outcome: a tester can count refund transactions after the failure. / "returns a transient error" names the trigger well enough to simulate, and "handles the failure" is a vague but still stated outcome, so it does not block the verdict. |
| AC-0020 | 3 | AMBIGUOUS | TESTABLE | 'without creating a duplicate business transaction' is a concrete outcome: a tester can count transactions after the failure and check there is exactly one or none. / 'handles the failure' is vague, but it describes what the system does, and the decisive check is the no-duplicate condition. / 'a dependent service returns a transient error' is enough to set up the test: inject a transient error from any dependent service during cart validation. |
| AC-0141 | 3 | AMBIGUOUS | TESTABLE | "without creating a duplicate business transaction" is an observable outcome: a tester can count refund transactions after the failure. / "handles the failure" describes system behaviour; per the rules it is an outcome, not a placeholder that blocks a verdict. / "a dependent service returns a transient error" is a trigger a tester can simulate, even though no specific service is named. |

## Disagreements: Decisions

| AC | run | you | dec | why (dec) |
|---|---|---|---|---|
| AC-0073 | 1 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.29 / A 0.42 / I 0.29 |
| AC-0199 | 1 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.40 / A 0.43 / I 0.17 |
| AC-0416 | 1 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.40 / A 0.41 / I 0.19 |
| AC-0020 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.49 / A 0.35 / I 0.16 |
| AC-0193 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.41 / A 0.32 / I 0.27 |
| AC-0206 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.53 / A 0.32 / I 0.15 |
| AC-0409 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.60 / A 0.27 / I 0.13 |
| AC-0073 | 2 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.29 / A 0.42 / I 0.29 |
| AC-0199 | 2 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.40 / A 0.43 / I 0.17 |
| AC-0416 | 2 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.40 / A 0.41 / I 0.19 |
| AC-0020 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.49 / A 0.35 / I 0.16 |
| AC-0193 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.41 / A 0.32 / I 0.27 |
| AC-0206 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.53 / A 0.32 / I 0.15 |
| AC-0409 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.60 / A 0.27 / I 0.13 |
| AC-0073 | 3 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.29 / A 0.42 / I 0.29 |
| AC-0199 | 3 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.40 / A 0.43 / I 0.17 |
| AC-0416 | 3 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.40 / A 0.41 / I 0.19 |
| AC-0020 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.49 / A 0.35 / I 0.16 |
| AC-0193 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.41 / A 0.32 / I 0.27 |
| AC-0206 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.53 / A 0.32 / I 0.15 |
| AC-0409 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.60 / A 0.27 / I 0.13 |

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
