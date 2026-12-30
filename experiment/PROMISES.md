# The five promises

What the refund service must do. Steve approved the promises and these readings of them. A change is a bug only if it breaks one of them.

| ID | Promise |
|---|---|
| **P1** | A standard customer can request a refund up to and including the 14th day after delivery, and not from the 15th |
| **P2** | A premium customer can request one up to and including the 30th day after delivery, and not from the 31st |
| **P3** | Refunds on an order never add up to more than was paid for it |
| **P4** | Sending the same refund request twice pays once |
| **P5** | A refund over $500 is not paid until a manager approves it |

## What the words mean

- **Day (P1, P2).** A calendar date in UTC. The delivery date is day 0, whatever the time of day.
- **Request date (P1, P2).** The date of the request counts, not the date of the approval. A request made in time can be approved later.
- **Add up (P3).** Refunds that are waiting for approval count as well as refunds that are paid. A refund equal to what is left is allowed.
- **Same request (P4).** The caller gives each request an ID. Sending an ID again with the same order and amount returns the first result. Sending it with a different order or amount is refused.
- **Over $500 (P5).** The limit is for one request. Exactly $500.00 is paid at once, and $500.01 waits.

## What nothing promises

These are not bugs, and no change is judged on them.

- Someone can avoid approval by splitting a large refund into several small ones.
- A manager can't reject a refund. A waiting refund holds its part of the order's total for good.
- The service doesn't check that the name given to `approve` belongs to a manager. The caller does that.
- Nothing is said about a request made before delivery.
- Nothing is saved. The service forgets everything when the program ends.
