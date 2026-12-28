# Held-out check of the AC classifier (W8-02)

15 AI-written criteria the prompt was never tuned on, labelled by a person before the model rated them. `ac-classifier@v7` on claude-haiku-5-5, 3 runs each.

| | Agreement with the labels |
|---|---|
| Classifier, exact label | 23/45 (51%) |
| Classifier, testable or not | 29/45 (64%) |
| Vague-word rule, exact label | 6/15 (40%) |
| Always answering AMBIGUOUS | 9/15 (60%) |

## Labels against ratings

| label \ rating | TESTABLE | AMBIGUOUS | INCOMPLETE |
|---|---|---|---|
| TESTABLE | 2 | 16 | 0 |
| AMBIGUOUS | 0 | 21 | 6 |
| INCOMPLETE | 0 | 0 | 0 |

## Disagreements

- **C63** (from AC-0043): labelled TESTABLE, rated AMBIGUOUS, AMBIGUOUS, AMBIGUOUS
  - Given a dependent service times out while a promotion eligibility request for scenario 14 is being processed, so the outcome is uncertain, when the user is shown the result and then resubmits the same request, then the message does not state that the transaction failed, a retry is offered only after status reconciliation completes, the resubmission shows the existing outcome where known, and no duplicate business transaction is created.
  - Label: no duplicate business transaction is created
  - Rating: The phrase "where known" leaves unclear when the resubmission must show the existing outcome, so two testers could disagree on the verdict. "Status reconciliation completes" names no observable signal, so testers cannot agree on when the retry option may appear. "does not state that the transaction failed" depends on undefined message wording, though the duplicate-transaction check is observable.
- **C59** (from AC-0042): labelled AMBIGUOUS, rated INCOMPLETE, INCOMPLETE, INCOMPLETE
  - Given a cart whose inventory, price and required customer data are valid, but a customer who does not meet <promotion eligibility rule> for <promotion>, when the user submits checkout with <promotion> applied, then the promotion is not applied, the user receives <defined ineligibility outcome> before payment submission, and a correlation identifier is recorded for the attempt.
  - Label: <promotion>
  - Rating: The AC leaves '<promotion eligibility rule>' and '<promotion>' as unfilled placeholders, so a tester cannot set up a customer who fails a specific rule. '<defined ineligibility outcome>' is a placeholder, so the error the user should receive is not defined and cannot be checked. 'a correlation identifier is recorded' gives no format or location to verify against, so the tester cannot confirm the recorded value.
- **C43** (from AC-0044): labelled AMBIGUOUS, rated INCOMPLETE, INCOMPLETE, AMBIGUOUS
  - Given the checkout API for promotion eligibility scenario 14 is under a load test using a <representative traffic mix and load level> with realistic payloads, when checkout requests are submitted for the duration of the test, then the measured 95th percentile response latency of the checkout API is at most 800 ms, reported as a percentile and not as an average alone.
  - Label: <representitive traffic mix and load level>
  - Rating: The Given clause contains the unfilled placeholder '<representative traffic mix and load level>', so the tester cannot tell which load to apply. 'Realistic payloads' does not name a payload set, so the tester cannot know which inputs to submit. The 800 ms p95 threshold is stated and observable, but the test cannot be set up without the load profile.
- **C48** (from AC-0066): labelled TESTABLE, rated AMBIGUOUS, AMBIGUOUS, AMBIGUOUS
  - Given a customer has submitted a payment authorization and the payment gateway times out before returning a result, when the timeout response is shown to the user, then the message does not state or imply that the transaction failed, does not expose processor internals, and offers a retry only after the final payment state has been reconciled.
  - Label: has very clear results
  - Rating: The words "does not state or imply that the transaction failed" leave open which wording counts as implying failure, so two testers could disagree on the verdict. "Does not expose processor internals" is not defined; the AC gives no list of forbidden fields or terms. "Offers a retry only after the final payment state has been reconciled" names no observable signal for when reconciliation completes, and the parent requirement's auditable evidence is not checked here.
- **C47** (from AC-0066): labelled TESTABLE, rated TESTABLE, TESTABLE, AMBIGUOUS
  - Given a customer has submitted a payment authorization with a business idempotency key and the first submission has a known outcome, when the customer resubmits the same payment with the same business idempotency key and the same business intent, then the user is shown the existing outcome of the first submission, the response returns the existing transaction, and exactly one payment charge exists for that idempotency key.
  - Label: idempotency key
  - Rating: The phrase "the same business intent" has no definition, so a tester cannot tell which payment fields must match for a resubmission to count as the same intent. The outcomes "shown the existing outcome", "returns the existing transaction" and "exactly one payment charge" are observable, but the matching condition that triggers them is not.
- **C45** (from AC-0044): labelled TESTABLE, rated AMBIGUOUS, AMBIGUOUS, AMBIGUOUS
  - Given a user submits checkout and a dependency times out before the outcome is known, when the user sees the result and submits again with the same business idempotency key, then the first message does not say the transaction failed and offers retry only after status reconciliation; the second submission shows the existing outcome where known; and exactly one order and one payment exist for that idempotency key.
  - Label: idempotency key
  - Rating: The phrase "where known" leaves the second submission's expected result undefined when the outcome is still unknown, so testers could disagree on the verdict. "Does not say the transaction failed" and "status reconciliation" have no defined message text or completion condition, so the retry-offer check has no clear pass or fail threshold. The dependency that times out and the timeout duration are not named, so the test setup is only partly specified.
- **C57** (from AC-0220): labelled TESTABLE, rated AMBIGUOUS, AMBIGUOUS, AMBIGUOUS
  - Given the login screen is showing a throttled or locked failed-login message, when the screen is checked by an automated accessibility scan and a keyboard-only walkthrough, then every interactive control has an accessible name, can be operated by keyboard and shows visible focus, and the error message is programmatically associated with the login form.
  - Label: Very clear requirements to be tested
  - Rating: The phrase "automated accessibility scan" names no tool, ruleset, or WCAG level, so two testers could reach different pass or fail verdicts on the same scan. "shows visible focus" has no threshold or measurable criterion, so whether a focus indicator is visible enough is a matter of judgment. "a throttled or locked failed-login message" does not say which state or how many failed attempts produce it, and the requirement does not state the threshold either.
- **C52** (from AC-0132): labelled TESTABLE, rated AMBIGUOUS, AMBIGUOUS, AMBIGUOUS
  - Given a refund exists for a customer order and the service is under a representative traffic mix with realistic payloads, when the refund state notification is requested repeatedly during a service test that excludes client network time, then the 95th percentile response time is at or below <refund state p95 latency target>, reported as a percentile and not as an average alone.
  - Label: 95th percentile
  - Rating: The threshold in 'at or below <refund state p95 latency target>' is an unfilled placeholder, so the pass/fail line is undefined. 'Representative traffic mix' and 'realistic payloads' have no stated values, so two testers could build different load conditions and reach different verdicts.
- **C56** (from AC-0220): labelled AMBIGUOUS, rated AMBIGUOUS, INCOMPLETE, AMBIGUOUS
  - Given a user has made <max failed login attempts> failed login attempts within <rate-limit time window>, when the user submits another login attempt, then the response is a 429 (throttled) or lock outcome that the user can tell apart from unauthenticated, unauthorized and validation outcomes, the on-screen message reads <approved throttled/locked user message>, and a correlated security event is recorded for the attempt.
  - Label: <rate-limit time window>
  - Rating: The placeholders <max failed login attempts> and <rate-limit time window> leave the tester without the number of attempts or the window needed to set up the throttling test. The on-screen text is the placeholder <approved throttled/locked user message>, so the expected message cannot be checked. "A correlated security event is recorded" does not say which actor, timestamp, decision, or business correlation identifier must appear in it, even though the parent requirement lists them.

## Limits

- 15 criteria from 9 originals, one person's labels.
- They are AI-written. The dataset's own criteria are five templates, all seen in tuning.
- 10 of 15 contain a `<placeholder>`, which may be easier to spot than unclear wording.
- 7 of 15 come from one requirement: Apply promotion eligibility - scenario 14.
- They come from runs 90 to 98. [ac-generation.md](ac-generation.md) shows a later run, 112 to 120.
- Opus 5.5 with the v6 prompt had already rated 12 of the 15 sampled criteria. Those ratings were in the database when the labels were made. The other 3 were blocked drafts, never rated.
- Every rating, with its llm_call id: [held-out-haiku-5-5-outputs.csv](held-out-haiku-5-5-outputs.csv).
- Cost: $0.0190.
