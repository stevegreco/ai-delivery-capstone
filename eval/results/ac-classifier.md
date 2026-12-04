# AC classifiers vs your labels (W3-03)

15 hand-labeled ACs from `eval/labels/ac_labels.csv`, 3 run(s) each. They follow 5 text patterns, 3 ACs each (some copies differ by one domain word), each under its own parent requirement.

## Agreement (all runs)

| Classifier | Agreement with you |
|---|---|
| Vague-word rule | 27/45 (60%) |
| Claude (`ac-classifier@v1`, claude-opus-5-5) | 38/45 (84%) |
| Decisions (`ac-label-decisions@v1`, gpt-6-luna) | 21/45 (47%) |

Claude cost for this run: $0.6211, logged in `llm_call` (ids 161–249).
Decisions cost for this run: $0.0015, logged in `llm_call` (ids 162–250).

## Confusion: Vague-word rule

| you \ rule | TESTABLE | AMBIGUOUS |
|---|---|---|
| TESTABLE | 0 | 9 |
| AMBIGUOUS | 0 | 27 |
| INCOMPLETE | 9 | 0 |

## Confusion: Claude

| you \ llm | TESTABLE | AMBIGUOUS | INCOMPLETE |
|---|---|---|---|
| TESTABLE | 8 | 1 | 0 |
| AMBIGUOUS | 0 | 27 | 0 |
| INCOMPLETE | 0 | 6 | 3 |

## Confusion: Decisions

| you \ dec | TESTABLE | AMBIGUOUS |
|---|---|---|
| TESTABLE | 6 | 3 |
| AMBIGUOUS | 12 | 15 |
| INCOMPLETE | 3 | 6 |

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
| AC-0073 | 1 | INCOMPLETE | AMBIGUOUS | 'the requested business outcome is completed' is a placeholder: it does not say which observable state (e.g. an authorized transaction) counts as success. / 'valid preconditions for payments' and 'performs the scenario' do not say which input or action is used, so two testers could set up different tests. / 'a correlation identifier is recorded' is observable, but it does not say where it is recorded or what it is linked to. |
| AC-0199 | 1 | INCOMPLETE | AMBIGUOUS | "the requested business outcome is completed" is a placeholder: it never says what step-up verification must produce, so testers could judge pass or fail differently. / "valid preconditions for identity" and "performs the scenario" do not say which identity state or which action triggers step-up verification. / Only "a correlation identifier is recorded" is directly observable. |
| AC-0416 | 1 | INCOMPLETE | AMBIGUOUS | "the requested business outcome is completed" is a placeholder: it does not say what state or value a tester should observe, so two testers could reach different verdicts. / "valid preconditions for compliance" and "performs the scenario" do not say which preconditions or which action, although "a correlation identifier is recorded" is observable. / The AC does not check the requirement's key behaviours: immutable history, policy-driven controls, and failing closed when required evidence is unavailable. |
| AC-0416 | 2 | INCOMPLETE | AMBIGUOUS | "the requested business outcome is completed" is a placeholder; the AC never says which outcome, so testers could judge completion differently. / "valid preconditions for compliance" and "performs the scenario" name no concrete inputs or actions, though "a correlation identifier is recorded" is observable. / The AC does not cover the requirement's fail-closed behaviour when required evidence is unavailable, or immutable history. |
| AC-0279 | 2 | TESTABLE | AMBIGUOUS | The five named attributes (requirement, release, actor, decision, timestamp) can be checked for presence, but 'sufficient for delivery assurance evidence' is an undefined quality bar, so two testers could disagree about whether present-but-empty or loosely formatted values pass. / 'The audit event' does not say which order-status action or decision triggers the event, so the tester must guess which event to inspect. |
| AC-0073 | 3 | INCOMPLETE | AMBIGUOUS | "the requested business outcome is completed" is a placeholder: it does not say what an authorized payment looks like (e.g. a status or a returned code), so two testers could reach different verdicts. / "valid preconditions for payments" and "performs the scenario" do not say which payment input or action is tested. / Only "a correlation identifier is recorded" is directly observable, and it does not say where it is recorded. |
| AC-0416 | 3 | INCOMPLETE | AMBIGUOUS | 'valid preconditions for compliance' and 'performs the scenario' are placeholders, so testers would set up and trigger different actions. / 'the requested business outcome is completed' names no concrete state, so two testers could reach different verdicts; only 'a correlation identifier is recorded' is directly observable. / The AC never checks the requirement's 'fail closed when required evidence is unavailable' or immutable-history behaviour. |

## Disagreements: Decisions

| AC | run | you | dec | why (dec) |
|---|---|---|---|---|
| AC-0073 | 1 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.17 / A 0.63 / I 0.20 |
| AC-0199 | 1 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.32 / A 0.49 / I 0.19 |
| AC-0416 | 1 | INCOMPLETE | TESTABLE | probabilities: T 0.56 / A 0.38 / I 0.06 |
| AC-0020 | 1 | AMBIGUOUS (unsure) | TESTABLE | probabilities: T 0.70 / A 0.24 / I 0.06 |
| AC-0141 | 1 | AMBIGUOUS (unsure) | TESTABLE | probabilities: T 0.58 / A 0.32 / I 0.10 |
| AC-0145 | 1 | AMBIGUOUS (unsure) | TESTABLE | probabilities: T 0.73 / A 0.25 / I 0.02 |
| AC-0193 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.61 / A 0.33 / I 0.06 |
| AC-0103 | 1 | TESTABLE | AMBIGUOUS | probabilities: T 0.40 / A 0.59 / I 0.01 |
| AC-0073 | 2 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.17 / A 0.63 / I 0.20 |
| AC-0199 | 2 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.32 / A 0.49 / I 0.19 |
| AC-0416 | 2 | INCOMPLETE | TESTABLE | probabilities: T 0.56 / A 0.38 / I 0.06 |
| AC-0020 | 2 | AMBIGUOUS (unsure) | TESTABLE | probabilities: T 0.70 / A 0.24 / I 0.06 |
| AC-0141 | 2 | AMBIGUOUS (unsure) | TESTABLE | probabilities: T 0.58 / A 0.32 / I 0.10 |
| AC-0145 | 2 | AMBIGUOUS (unsure) | TESTABLE | probabilities: T 0.73 / A 0.25 / I 0.02 |
| AC-0193 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.61 / A 0.33 / I 0.06 |
| AC-0103 | 2 | TESTABLE | AMBIGUOUS | probabilities: T 0.40 / A 0.59 / I 0.01 |
| AC-0073 | 3 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.17 / A 0.63 / I 0.20 |
| AC-0199 | 3 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.32 / A 0.49 / I 0.19 |
| AC-0416 | 3 | INCOMPLETE | TESTABLE | probabilities: T 0.56 / A 0.38 / I 0.06 |
| AC-0020 | 3 | AMBIGUOUS (unsure) | TESTABLE | probabilities: T 0.70 / A 0.24 / I 0.06 |
| AC-0141 | 3 | AMBIGUOUS (unsure) | TESTABLE | probabilities: T 0.58 / A 0.32 / I 0.10 |
| AC-0145 | 3 | AMBIGUOUS (unsure) | TESTABLE | probabilities: T 0.73 / A 0.25 / I 0.02 |
| AC-0193 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.61 / A 0.33 / I 0.06 |
| AC-0103 | 3 | TESTABLE | AMBIGUOUS | probabilities: T 0.40 / A 0.59 / I 0.01 |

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

- The reasons for patterns 1 and 4 in the labels were drafted by Claude (see the labeling guide), so Claude agreeing on those is not independent evidence.
- Decisions returns no reasons; its 'why' column is the label probabilities.
- 5 text patterns is a smoke test, not a benchmark.
