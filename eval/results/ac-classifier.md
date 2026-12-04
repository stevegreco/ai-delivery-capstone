# AC classifier vs your labels (W3-03)

15 hand-labeled ACs from `eval/labels/ac_labels.csv`. They are 5 distinct texts, 3 times each, so agreement moves in steps of 3.

## Agreement

| Classifier | Agreement with you |
|---|---|
| Vague-word rule | 6/15 (40%) |
| Claude (`ac-classifier@v1`, claude-opus-5-5) | 9/15 (60%) |

Claude cost for this run: $0.2077, logged in `llm_call` (ids 87–101).

## Confusion: vague-word rule

| you \ rule | TESTABLE | AMBIGUOUS |
|---|---|---|
| TESTABLE | 0 | 6 |
| AMBIGUOUS | 3 | 6 |

## Confusion: Claude

| you \ llm | TESTABLE | AMBIGUOUS | INCOMPLETE |
|---|---|---|---|
| TESTABLE | 2 | 4 | 0 |
| AMBIGUOUS | 0 | 7 | 2 |

## Consistency on identical AC text (Claude; each copy has its own parent requirement)

- ['AMBIGUOUS', 'INCOMPLETE']: The user receives a stable result code and an actionable message for a rejected or failed request.
- ['AMBIGUOUS', 'TESTABLE']: The audit event contains requirement, release, actor, decision, and timestamp attributes sufficient for delivery assurance evidence.

## Disagreements: Claude

| AC | you | llm | why (llm) |
|---|---|---|---|
| AC-0199 | AMBIGUOUS | INCOMPLETE | "when the user performs the scenario" names no concrete action or input, so a tester cannot tell what to execute, and step-up verification is never mentioned. / "valid preconditions for identity" does not say what identity state is required, such as an authenticated session or an enrolled verification factor. / "the requested business outcome is completed" is a placeholder; only "a correlation identifier is recorded" is directly observable. |
| AC-0020 | TESTABLE (unsure) | AMBIGUOUS | "without creating a duplicate business transaction" is an observable outcome, but "handles the failure" does not say what should happen, such as a retry, an error returned to the caller, or the cart state, so testers could reach different verdicts. / "a dependent service" and "a transient error" do not name which service or which error condition to simulate, even though the requirement calls for clear error outcomes. |
| AC-0141 | TESTABLE (unsure) | AMBIGUOUS | "without creating a duplicate business transaction" is observable: a tester can count refund transactions after the error. / "handles the failure" is not defined, so one tester could pass a silent retry while another expects an error response. The requirement asks for clear error outcomes, but the AC states none. / "a dependent service" and "a transient error" do not say which service or error to simulate, which leaves the test setup open to interpretation. |
| AC-0145 | TESTABLE (unsure) | AMBIGUOUS | The outcome 'without creating a duplicate business transaction' is observable: count the refund transactions after the error. / 'handles the failure' does not state the observable failure behavior the requirement asks for (retry, error code or status), so two testers could reach different verdicts. / 'a dependent service' and 'a transient error' do not identify which dependency or which error to inject. |
| AC-0409 | AMBIGUOUS | INCOMPLETE | "a rejected or failed request" does not say which request, input or failure condition in scenario 11 the tester should trigger, nor which result code is expected. / "actionable message" has no stated content, so its pass condition is a judgement call. / The AC never mentions the parent requirement's outcome of preserved audit evidence (actor, timestamp, decision, business correlation identifiers), so that outcome cannot be checked from it. |
| AC-0279 | TESTABLE | AMBIGUOUS | The attributes "requirement, release, actor, decision, and timestamp" are concrete and can be checked for presence. / "sufficient for delivery assurance evidence" is a subjective qualifier with no stated criteria, such as non-empty values or a timestamp format, so two testers could reach different verdicts. / "The audit event" does not say which action in the scenario 15 order status flow emits it, so the trigger must be assumed. |

## Disagreements: vague-word rule

| AC | you | rule | why (rule) |
|---|---|---|---|
| AC-0073 | AMBIGUOUS | TESTABLE | no vague term |
| AC-0199 | AMBIGUOUS | TESTABLE | no vague term |
| AC-0416 | AMBIGUOUS | TESTABLE | no vague term |
| AC-0020 | TESTABLE (unsure) | AMBIGUOUS | vague: handles |
| AC-0141 | TESTABLE (unsure) | AMBIGUOUS | vague: handles |
| AC-0145 | TESTABLE (unsure) | AMBIGUOUS | vague: handles |
| AC-0018 | TESTABLE | AMBIGUOUS | vague: sufficient |
| AC-0103 | TESTABLE | AMBIGUOUS | vague: sufficient |
| AC-0279 | TESTABLE | AMBIGUOUS | vague: sufficient |

## Caveats

- No labeled AC is `INCOMPLETE`, so agreement on that label isn't measured.
- The reasons for patterns 1 and 4 in the labels were drafted by Claude (see the labeling guide), so Claude agreeing on those is not independent evidence.
- 5 distinct texts is a smoke test, not a benchmark.
