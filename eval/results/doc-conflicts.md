# Conflicts between current documents

Written by `find-conflicts --report` from `eval/conflicts/results.json`. The AI flags; the
requirement owner decides. No one has checked these results by hand yet.

## Real documents

- Compared 397 pairs from 110 statements in 7 documents.
- Flagged as conflicts: 0.
- Other answers: different scope 97, different wording 6, unrelated 294.
- Answers that failed the quote check: 0. Pairs with no answer: 0.

## Planted cases (synthetic, not from the dataset)

- Conflicts caught: 3 of 3.
- False alarms: 0 of 3 lookalikes.
- Pairs with no answer: 0.

| Case | About | Expected | Answer | Quote check | Result | Similarity |
|---|---|---|---|---|---|---|
| P1 | refund window | CONFLICT | CONFLICT | SUPPORTED | CAUGHT | 0.89 |
| P2 | different wording | DIFFERENT_WORDING | DIFFERENT_WORDING | SUPPORTED | CLEARED | 0.88 |
| P3 | duplicate request | CONFLICT | CONFLICT | SUPPORTED | CAUGHT | 0.82 |
| P4 | different scope | DIFFERENT_SCOPE | DIFFERENT_SCOPE | SUPPORTED | CLEARED | 0.68 |
| P5 | stricter but compatible | NOT_CONFLICT | DIFFERENT_SCOPE | SUPPORTED | CLEARED | 0.90 |
| P6 | latency limit | CONFLICT | CONFLICT | SUPPORTED | CAUGHT | 0.81 |

## Runs

| Part | Date (UTC) | Model | Prompt | Calls | Tokens in / out | Cost |
|---|---|---|---|---|---|---|
| Real | 2026-12-29 15:38 | claude-haiku-5-5 | doc-conflicts@v1 | 40 | 165,230 / 92,625 | $0.0590 |
| Planted | 2026-12-29 15:36 | claude-haiku-5-5 | doc-conflicts@v1 | 1 | 1,973 / 1,357 | $0.0009 |

## Limits

- Six planted cases are a tiny sample. They show that the check can work, not how often it does.
- Claude wrote the planted cases and a Claude model judged them, so they share blind spots.
- Planted pairs go straight to the AI. The table shows their similarity, but they don't test
  whether a real conflict would be paired.
- Only close statements are compared: the 5 nearest to each, at a similarity of 0.60
  or more. A conflict between statements that look unalike is missed.
- Statements in the same passage are not compared, nor are conflicts that need three statements.
- Each pair was judged once. An answer can change between runs.
