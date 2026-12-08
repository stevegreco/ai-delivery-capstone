# AC classifiers vs your labels (W3-03)

15 hand-labeled ACs from `eval/labels/ac_labels.csv`, 3 run(s) each. They follow 5 text patterns, 3 ACs each (some copies differ by one domain word), each under its own parent requirement.

## Agreement (all runs)

| Classifier | Agreement with you |
|---|---|
| Vague-word rule | 27/45 (60%) |
| Claude (`ac-classifier@v6`, claude-opus-5-5) | 42/45 (93%) |
| Decisions (`ac-label-decisions@v6`, gpt-6-luna) | 12/45 (27%) |

Claude cost for this run: $0.5856, logged in `llm_call` (ids 723–811).
Decisions cost for this run: $0.0021, logged in `llm_call` (ids 724–812).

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
| AMBIGUOUS | 0 | 26 | 1 |
| INCOMPLETE | 0 | 2 | 7 |

## Confusion: Decisions

| you \ dec | TESTABLE | AMBIGUOUS | INCOMPLETE |
|---|---|---|---|
| TESTABLE | 6 | 3 | 0 |
| AMBIGUOUS | 18 | 6 | 3 |
| INCOMPLETE | 6 | 3 | 0 |

## Stability: Claude

| AC | text # | labels across runs |
|---|---|---|
| AC-0073 | 1 | I, I, I |
| AC-0199 | 2 | I, I, I |
| AC-0416 | 3 | I, A, A |
| AC-0020 | 4 | A, A, A |
| AC-0141 | 4 | A, A, A |
| AC-0145 | 4 | A, A, A |
| AC-0193 | 5 | A, A, A |
| AC-0206 | 5 | A, A, A |
| AC-0409 | 5 | A, I, A |
| AC-0018 | 6 | T, T, T |
| AC-0103 | 6 | T, T, T |
| AC-0279 | 6 | T, T, T |
| AC-0132 | 7 | A, A, A |
| AC-0297 | 8 | A, A, A |
| AC-0385 | 9 | A, A, A |

- Same input, repeated (3 runs): 2 AC(s) flipped: AC-0416, AC-0409.
- Same text, different requirement: every shared text got the same majority label.

## Stability: Decisions

| AC | text # | labels across runs |
|---|---|---|
| AC-0073 | 1 | A, A, A |
| AC-0199 | 2 | T, T, T |
| AC-0416 | 3 | T, T, T |
| AC-0020 | 4 | T, T, T |
| AC-0141 | 4 | T, T, T |
| AC-0145 | 4 | T, T, T |
| AC-0193 | 5 | T, T, T |
| AC-0206 | 5 | T, T, T |
| AC-0409 | 5 | T, T, T |
| AC-0018 | 6 | T, T, T |
| AC-0103 | 6 | A, A, A |
| AC-0279 | 6 | T, T, T |
| AC-0132 | 7 | I, I, I |
| AC-0297 | 8 | A, A, A |
| AC-0385 | 9 | A, A, A |

- Same input, repeated (3 runs): no AC ever changed label.
- Same text, different requirement: text # 6 got different majority labels.

## Disagreements: Claude

| AC | run | you | llm | why (llm) |
|---|---|---|---|---|
| AC-0416 | 2 | INCOMPLETE | AMBIGUOUS | 'the requested business outcome is completed' is a placeholder: the AC never says what outcome (e.g. history preserved, control enforced) a tester should check, so verdicts could differ. / 'a correlation identifier is recorded' is observable, but one observable check is not enough when the main outcome is undefined. / 'valid preconditions for compliance' and 'performs the scenario' are vague, and the fail-closed behaviour from the requirement is not covered. |
| AC-0409 | 2 | AMBIGUOUS | INCOMPLETE | "a rejected or failed request" does not say which request or failure condition to trigger, and the AC is unrelated to the parent requirement's audit evidence for scenario 11, so the test cannot be set up. / "stable result code" names no expected code, so there is nothing to compare the response against. / "actionable message" has no stated content, so testers could disagree on whether a message passes. |
| AC-0416 | 3 | INCOMPLETE | AMBIGUOUS | 'the requested business outcome is completed' is a placeholder: it names no concrete state or value, so two testers could reach different verdicts. / 'a correlation identifier is recorded' is observable, but one observable check is not enough when the main outcome cannot be judged. / 'valid preconditions for compliance' and 'performs the scenario' do not say which inputs or action scenario 14 uses, which weakens test setup. |

## Disagreements: Decisions

| AC | run | you | dec | why (dec) |
|---|---|---|---|---|
| AC-0073 | 1 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.38 / A 0.44 / I 0.18 |
| AC-0199 | 1 | INCOMPLETE | TESTABLE | probabilities: T 0.41 / A 0.40 / I 0.19 |
| AC-0416 | 1 | INCOMPLETE | TESTABLE | probabilities: T 0.49 / A 0.38 / I 0.13 |
| AC-0020 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.49 / A 0.32 / I 0.19 |
| AC-0141 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.44 / A 0.43 / I 0.13 |
| AC-0145 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.62 / A 0.28 / I 0.10 |
| AC-0193 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.51 / A 0.32 / I 0.17 |
| AC-0206 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.62 / A 0.28 / I 0.10 |
| AC-0409 | 1 | AMBIGUOUS | TESTABLE | probabilities: T 0.55 / A 0.30 / I 0.15 |
| AC-0103 | 1 | TESTABLE | AMBIGUOUS | probabilities: T 0.42 / A 0.44 / I 0.14 |
| AC-0132 | 1 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.20 / A 0.36 / I 0.44 |
| AC-0073 | 2 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.38 / A 0.44 / I 0.18 |
| AC-0199 | 2 | INCOMPLETE | TESTABLE | probabilities: T 0.41 / A 0.40 / I 0.19 |
| AC-0416 | 2 | INCOMPLETE | TESTABLE | probabilities: T 0.49 / A 0.38 / I 0.13 |
| AC-0020 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.49 / A 0.32 / I 0.19 |
| AC-0141 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.44 / A 0.43 / I 0.13 |
| AC-0145 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.62 / A 0.28 / I 0.10 |
| AC-0193 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.51 / A 0.32 / I 0.17 |
| AC-0206 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.62 / A 0.28 / I 0.10 |
| AC-0409 | 2 | AMBIGUOUS | TESTABLE | probabilities: T 0.55 / A 0.30 / I 0.15 |
| AC-0103 | 2 | TESTABLE | AMBIGUOUS | probabilities: T 0.42 / A 0.44 / I 0.14 |
| AC-0132 | 2 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.20 / A 0.36 / I 0.44 |
| AC-0073 | 3 | INCOMPLETE | AMBIGUOUS | probabilities: T 0.38 / A 0.44 / I 0.18 |
| AC-0199 | 3 | INCOMPLETE | TESTABLE | probabilities: T 0.41 / A 0.40 / I 0.19 |
| AC-0416 | 3 | INCOMPLETE | TESTABLE | probabilities: T 0.49 / A 0.38 / I 0.13 |
| AC-0020 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.49 / A 0.32 / I 0.19 |
| AC-0141 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.44 / A 0.43 / I 0.13 |
| AC-0145 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.62 / A 0.28 / I 0.10 |
| AC-0193 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.51 / A 0.32 / I 0.17 |
| AC-0206 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.62 / A 0.28 / I 0.10 |
| AC-0409 | 3 | AMBIGUOUS | TESTABLE | probabilities: T 0.55 / A 0.30 / I 0.15 |
| AC-0103 | 3 | TESTABLE | AMBIGUOUS | probabilities: T 0.42 / A 0.44 / I 0.14 |
| AC-0132 | 3 | AMBIGUOUS | INCOMPLETE | probabilities: T 0.20 / A 0.36 / I 0.44 |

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
