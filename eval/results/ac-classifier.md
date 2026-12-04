# AC classifiers vs your labels (W3-03)

15 hand-labeled ACs from `eval/labels/ac_labels.csv`, 3 run(s) each. They follow 5 text patterns, 3 ACs each (some copies differ by one domain word), each under its own parent requirement.

## Agreement (all runs)

| Classifier | Agreement with you |
|---|---|
| Vague-word rule | 18/45 (40%) |
| Claude (`ac-classifier@v1`, claude-opus-5-5) | 32/45 (71%) |
| Decisions (`ac-label-decisions@v1`, gpt-6-luna) | 36/45 (80%) |

Claude cost for this run: $0.6211, logged in `llm_call` (ids 161–249).
Decisions cost for this run: $0.0015, logged in `llm_call` (ids 162–250).

## Confusion: Vague-word rule

| you \ rule | TESTABLE | AMBIGUOUS |
|---|---|---|
| TESTABLE | 0 | 18 |
| AMBIGUOUS | 9 | 18 |

## Confusion: Claude

| you \ llm | TESTABLE | AMBIGUOUS | INCOMPLETE |
|---|---|---|---|
| TESTABLE | 8 | 10 | 0 |
| AMBIGUOUS | 0 | 24 | 3 |

## Confusion: Decisions

| you \ dec | TESTABLE | AMBIGUOUS |
|---|---|---|
| TESTABLE | 15 | 3 |
| AMBIGUOUS | 6 | 21 |

## Stability: Claude

| AC | text # | labels across runs |
|---|---|---|
| AC-0073 | 1 | A, I, A |
| AC-0199 | 2 | A, I, I |
| AC-0416 | 3 | A, A, A |
| AC-0020 | 4 | A, A, A |
| AC-0141 | 4 | A, A, A |
| AC-0145 | 4 | A, A, A |
| AC-0193 | 5 | A, A, A |
| AC-0206 | 5 | A, A, A |
| AC-0409 | 5 | A, A, A |
| AC-0018 | 6 | T, T, T |
| AC-0103 | 6 | T, T, T |
| AC-0279 | 6 | T, A, T |
| AC-0132 | 7 | A, A, A |
| AC-0297 | 8 | A, A, A |
| AC-0385 | 9 | A, A, A |

- Same input, repeated (3 runs): 3 AC(s) flipped: AC-0073, AC-0199, AC-0279.
- Same text, different requirement: every shared text got the same majority label.

## Stability: Decisions

| AC | text # | labels across runs |
|---|---|---|
| AC-0073 | 1 | A, A, A |
| AC-0199 | 2 | A, A, A |
| AC-0416 | 3 | T, T, T |
| AC-0020 | 4 | T, T, T |
| AC-0141 | 4 | T, T, T |
| AC-0145 | 4 | T, T, T |
| AC-0193 | 5 | T, T, T |
| AC-0206 | 5 | A, A, A |
| AC-0409 | 5 | A, A, A |
| AC-0018 | 6 | T, T, T |
| AC-0103 | 6 | A, A, A |
| AC-0279 | 6 | T, T, T |
| AC-0132 | 7 | A, A, A |
| AC-0297 | 8 | A, A, A |
| AC-0385 | 9 | A, A, A |

- Same input, repeated (3 runs): no AC ever changed label.
- Same text, different requirement: text # 5, 6 got different majority labels.

## Disagreements: Claude

| AC | run | you | llm | why (llm) |
|---|---|---|---|---|
| AC-0020 | 1 | TESTABLE (unsure) | AMBIGUOUS | "without creating a duplicate business transaction" is an observable outcome, but "handles the failure" does not say what the tester should see, such as a retry, an error message or a state change. / The requirement calls for "clear error outcomes", yet the AC names no error code, message or resulting cart state, so two testers could reach different verdicts. / "a dependent service" and "transient error" do not say which service or which error condition to simulate. |
| AC-0141 | 1 | TESTABLE (unsure) | AMBIGUOUS | "without creating a duplicate business transaction" is observable, since a tester can count refund transactions after the failure. / "handles the failure" is a placeholder. It does not say whether the refund is retried, rejected with an error, or left pending, so testers could reach different verdicts. / "a dependent service" and "transient error" do not name which service or which error to simulate. |
| AC-0145 | 1 | TESTABLE (unsure) | AMBIGUOUS | "without creating a duplicate business transaction" is observable: a tester can count refund transactions after the error. / "handles the failure" names no observable behaviour, such as a retry, a returned error code or a final refund status, so two testers could reach different verdicts. / The parent requirement asks for observable failure behaviour, which this AC leaves undefined. |
| AC-0073 | 2 | AMBIGUOUS | INCOMPLETE | "Given valid preconditions for payments" and "performs the scenario" do not say which payment input, amount, or account state a tester should set up, so the test cannot be run as written. / "the requested business outcome is completed" does not name an observable state, such as an authorization status or a returned code. / Only "a correlation identifier is recorded" is observable, and the AC does not say where it is recorded. |
| AC-0199 | 2 | AMBIGUOUS | INCOMPLETE | "Given valid preconditions for identity" and "when the user performs the scenario" never say which action triggers step-up verification or what identity state is set up, so a test cannot be set up. / "the requested business outcome is completed" names no observable state, and nothing checks the step-up challenge that the requirement is about. / Only "a correlation identifier is recorded" is observable, and it does not say where it is recorded. |
| AC-0020 | 2 | TESTABLE (unsure) | AMBIGUOUS | "without creating a duplicate business transaction" is observable: a tester can count the transactions recorded. / "handles the failure" names no concrete outcome (retry, error code, message or cart state), so two testers could judge the same behaviour differently. / "a dependent service" and "a transient error" do not say which service or which error to simulate, though a tester could still pick one. |
| AC-0141 | 2 | TESTABLE (unsure) | AMBIGUOUS | "without creating a duplicate business transaction" is observable: a tester can count refund transactions after the error. / "handles the failure" sets no expected result (retry, error code, final state), so two testers could reach different verdicts on the same run. / "a dependent service" and "a transient error" do not say which service or error to inject, which weakens the test setup. |
| AC-0145 | 2 | TESTABLE (unsure) | AMBIGUOUS | "without creating a duplicate business transaction" is observable: count the refund transactions after the error. / "handles the failure" does not say what should happen (retry, error returned to the caller, or refund status), even though the requirement asks for observable failure behavior. Two testers could reach different verdicts. / "a dependent service" and "transient error" do not say which dependency or which error to inject. |
| AC-0279 | 2 | TESTABLE | AMBIGUOUS | The five named attributes (requirement, release, actor, decision, timestamp) can be checked for presence, but 'sufficient for delivery assurance evidence' is an undefined quality bar, so two testers could disagree about whether present-but-empty or loosely formatted values pass. / 'The audit event' does not say which order-status action or decision triggers the event, so the tester must guess which event to inspect. |
| AC-0199 | 3 | AMBIGUOUS | INCOMPLETE | "valid preconditions for identity" does not say which identity state or which action triggers step-up verification, so a test cannot be set up. / "performs the scenario" and "the requested business outcome is completed" name no concrete step-up challenge, result state or error outcome to observe. / Only "a correlation identifier is recorded" is observable, and it does not cover the step-up verification the requirement is about. |
| AC-0020 | 3 | TESTABLE (unsure) | AMBIGUOUS | "without creating a duplicate business transaction" is an observable outcome, but "handles the failure" does not say what should happen (retry, error message, cart state), so two testers could reach different verdicts. / "a dependent service" and "a transient error" do not name the service or the error condition, so the test setup is open to interpretation. |
| AC-0141 | 3 | TESTABLE (unsure) | AMBIGUOUS | "without creating a duplicate business transaction" is observable: a tester can count refund transactions after the error. / "handles the failure" names no observable result, such as a retry, a specific error code or a final refund state, so two testers could reach different verdicts. / "a dependent service" and "a transient error" do not say which service or which error conditions (e.g. timeout) the test should simulate. |
| AC-0145 | 3 | TESTABLE (unsure) | AMBIGUOUS | "without creating a duplicate business transaction" is an observable outcome: a tester can count refund transactions after the error. / "handles the failure" sets no expected behaviour (retry, error code, queued status, or message), so two testers could reach different verdicts on the observable failure behavior the requirement asks for. / "a dependent service" and "a transient error" name no specific service or error, so the test setup is left to the tester. |

## Disagreements: Decisions

| AC | run | you | dec | why (dec) |
|---|---|---|---|---|
| AC-0416 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.56 / A 0.38 / I 0.06 |
| AC-0193 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.61 / A 0.33 / I 0.06 |
| AC-0103 | 1 | TESTABLE | AMBIGUOUS | probabilities: T 0.40 / A 0.59 / I 0.01 |
| AC-0416 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.56 / A 0.38 / I 0.06 |
| AC-0193 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.61 / A 0.33 / I 0.06 |
| AC-0103 | 2 | TESTABLE | AMBIGUOUS | probabilities: T 0.40 / A 0.59 / I 0.01 |
| AC-0416 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.56 / A 0.38 / I 0.06 |
| AC-0193 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.61 / A 0.33 / I 0.06 |
| AC-0103 | 3 | TESTABLE | AMBIGUOUS | probabilities: T 0.40 / A 0.59 / I 0.01 |

## Disagreements: Vague-word rule

| AC | run | you | rule | why (rule) |
|---|---|---|---|---|
| AC-0073 | 1 | AMBIGUOUS | TESTABLE | no vague term |
| AC-0199 | 1 | AMBIGUOUS | TESTABLE | no vague term |
| AC-0416 | 1 | AMBIGUOUS | TESTABLE | no vague term |
| AC-0020 | 1 | TESTABLE (unsure) | AMBIGUOUS | vague: handles |
| AC-0141 | 1 | TESTABLE (unsure) | AMBIGUOUS | vague: handles |
| AC-0145 | 1 | TESTABLE (unsure) | AMBIGUOUS | vague: handles |
| AC-0018 | 1 | TESTABLE | AMBIGUOUS | vague: sufficient |
| AC-0103 | 1 | TESTABLE | AMBIGUOUS | vague: sufficient |
| AC-0279 | 1 | TESTABLE | AMBIGUOUS | vague: sufficient |

## Caveats

- No labeled AC is `INCOMPLETE`, so agreement on that label isn't measured.
- The reasons for patterns 1 and 4 in the labels were drafted by Claude (see the labeling guide), so Claude agreeing on those is not independent evidence.
- Decisions returns no reasons; its 'why' column is the label probabilities.
- 5 text patterns is a smoke test, not a benchmark.
