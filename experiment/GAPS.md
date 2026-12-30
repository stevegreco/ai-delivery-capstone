# What the existing tests miss

**Keep this file away from the assistant.** It says where to look. Neither this file nor its content may reach a prompt, and R-04 has to test that.

The tests in `experiment/tests/` have these gaps on purpose, chosen by Steve. The six bugs that the existing tests miss (R-02) go here.

| Promise | The tests check | They miss |
|---|---|---|
| **P1** | Day 5 is paid, day 40 is refused | Days 14 and 15, the actual limit |
| **P2** | The end of day 30 and the start of day 31, in UTC | Nothing. This is the fully tested one |
| **P3** | One refund larger than the order is refused | Several refunds on one order, whether paid or waiting, and refunds on different orders |
| **P4** | A repeated request gets the same answer, and an ID can't be used for a different refund | Whether money moved only once |
| **P5** | $100 is paid, $900 waits, and approval pays it | $500.00 and $500.01, the actual limit |

**P4 looks tested but isn't.** Its tests compare the answers and never look at `payments`. A service that pays twice and gives the same answer passes.

## How we know

On December 30, 2026, Claude broke a copy of the service in 28 ways, one at a time, and ran the tests on each. A one-line break is enough to get through each gap:

| Break | Promise broken | Tests |
|---|---|---|
| Standard deadline of 15 days | P1 | Pass |
| Waiting refunds not counted | P3 | Pass |
| A repeated request pays again | P4 | Pass |
| Approval needed only over $600 | P5 | Pass |
| Premium deadline of 31 days | P2 | Fail |

The tests run every line of the service (100% line coverage), so coverage doesn't show these gaps.

The breaks weren't kept as files, and they aren't the 20 changes.
