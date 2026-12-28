# Held-out check of the AC classifier (W8-02)

15 AI-written criteria the prompt was never tuned on, labelled by a person before the model rated them. `ac-classifier@v7` on claude-sonnet-5-6, 3 runs each.

| | Agreement with the labels |
|---|---|
| Classifier, exact label | 26/45 (58%) |
| Classifier, testable or not | 39/45 (87%) |
| Vague-word rule, exact label | 6/15 (40%) |
| Always answering AMBIGUOUS | 9/15 (60%) |

## Labels against ratings

| label \ rating | TESTABLE | AMBIGUOUS | INCOMPLETE |
|---|---|---|---|
| TESTABLE | 12 | 5 | 1 |
| AMBIGUOUS | 0 | 14 | 13 |
| INCOMPLETE | 0 | 0 | 0 |

## Disagreements

- **C60** (from AC-0042): labelled AMBIGUOUS, rated INCOMPLETE, INCOMPLETE, INCOMPLETE
  - Given a checkout with <promotion> applied that has already been submitted successfully with a business idempotency key, when the same checkout request is submitted again with the same business idempotency key, then no additional order or payment is created, the user is shown the existing outcome, and the correlation identifier recorded for the original order is unchanged.
  - Label: <promotion>
  - Rating: "<promotion>" is an unfilled placeholder, so the tester cannot tell which promotion to apply when setting up the checkout. The outcomes "no additional order or payment is created", "shown the existing outcome" and "correlation identifier ... is unchanged" are observable; the gap is in the test input.
- **C59** (from AC-0042): labelled AMBIGUOUS, rated INCOMPLETE, INCOMPLETE, INCOMPLETE
  - Given a cart whose inventory, price and required customer data are valid, but a customer who does not meet <promotion eligibility rule> for <promotion>, when the user submits checkout with <promotion> applied, then the promotion is not applied, the user receives <defined ineligibility outcome> before payment submission, and a correlation identifier is recorded for the attempt.
  - Label: <promotion>
  - Rating: "<promotion eligibility rule>" and "<promotion>" are unfilled placeholders, so the tester cannot choose a promotion or build a customer who fails its rule. "<defined ineligibility outcome>" is also unfilled, so the message, code or state the user should receive is not specified.
- **C43** (from AC-0044): labelled AMBIGUOUS, rated INCOMPLETE, INCOMPLETE, INCOMPLETE
  - Given the checkout API for promotion eligibility scenario 14 is under a load test using a <representative traffic mix and load level> with realistic payloads, when checkout requests are submitted for the duration of the test, then the measured 95th percentile response latency of the checkout API is at most 800 ms, reported as a percentile and not as an average alone.
  - Label: <representitive traffic mix and load level>
  - Rating: The load is only the unfilled placeholder "<representative traffic mix and load level>", so a tester cannot set up the load test. "For the duration of the test" gives no duration, so the run over which the 95th percentile is measured is undefined.
- **C51** (from AC-0077): labelled AMBIGUOUS, rated INCOMPLETE, AMBIGUOUS, AMBIGUOUS
  - Given a payment authorization request is submitted and the payment gateway does not respond, when the platform applies its gateway timeout of <authorization timeout duration>, then the user sees the dependency-timeout message within <maximum time to show timeout message> of submission, and the 95th percentile latency of authorization responses under a representative traffic mix is <authorization p95 latency target> or less.
  - Label: <authorization timeout duration> and <maximum time to show timeout message>
  - Rating: "Under a representative traffic mix" does not say which requests, proportions or load to use, so the p95 latency test cannot be set up. "<authorization timeout duration>", "<maximum time to show timeout message>" and "<authorization p95 latency target>" are unfilled placeholders, so there are no thresholds to judge pass or fail.
- **C48** (from AC-0066): labelled TESTABLE, rated AMBIGUOUS, AMBIGUOUS, AMBIGUOUS
  - Given a customer has submitted a payment authorization and the payment gateway times out before returning a result, when the timeout response is shown to the user, then the message does not state or imply that the transaction failed, does not expose processor internals, and offers a retry only after the final payment state has been reconciled.
  - Label: has very clear results
  - Rating: "State or imply that the transaction failed" sets no approved wording or rule for what counts as implying failure, so two testers could judge the same message differently. "Processor internals" does not say which data is prohibited, such as error codes, processor names or stack traces.
- **C52** (from AC-0132): labelled TESTABLE, rated INCOMPLETE, AMBIGUOUS, AMBIGUOUS
  - Given a refund exists for a customer order and the service is under a representative traffic mix with realistic payloads, when the refund state notification is requested repeatedly during a service test that excludes client network time, then the 95th percentile response time is at or below <refund state p95 latency target>, reported as a percentile and not as an average alone.
  - Label: 95th percentile
  - Rating: "Representative traffic mix with realistic payloads" and "requested repeatedly" give no traffic mix, payloads, request rate or duration, so the tester cannot tell which load to apply. "<refund state p95 latency target>" is an unfilled placeholder, so there is no threshold to decide pass or fail.
- **C56** (from AC-0220): labelled AMBIGUOUS, rated INCOMPLETE, INCOMPLETE, INCOMPLETE
  - Given a user has made <max failed login attempts> failed login attempts within <rate-limit time window>, when the user submits another login attempt, then the response is a 429 (throttled) or lock outcome that the user can tell apart from unauthenticated, unauthorized and validation outcomes, the on-screen message reads <approved throttled/locked user message>, and a correlated security event is recorded for the attempt.
  - Label: <rate-limit time window>
  - Rating: "<max failed login attempts>" and "<rate-limit time window>" are unfilled placeholders, so a tester cannot set up the preconditions. "429 (throttled) or lock outcome" does not say which response is expected, and "<approved throttled/locked user message>" gives no text to compare on screen. "a correlated security event" does not name the fields to check, although the requirement lists actor, timestamp, decision and business correlation identifiers.

## Limits

- 15 criteria from 9 originals, one person's labels.
- They are AI-written. The dataset's own criteria are five templates, all seen in tuning.
- 10 of 15 contain a `<placeholder>`, which may be easier to spot than unclear wording.
- 7 of 15 come from one requirement: Apply promotion eligibility - scenario 14.
- They come from runs 90 to 98. [ac-generation.md](ac-generation.md) shows a later run, 112 to 120.
- Opus 5.5 with the v6 prompt had already rated 12 of the 15 sampled criteria. Those ratings were in the database when the labels were made. The other 3 were blocked drafts, never rated.
- Every rating, with its llm_call id: [held-out-sonnet-5-6-outputs.csv](held-out-sonnet-5-6-outputs.csv).
- Cost: $0.2777.
