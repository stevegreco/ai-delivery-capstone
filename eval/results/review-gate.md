# W5-04 demo: the human review gate (2026-12-08)

The demo makes no LLM calls. It runs one script (below) on the 26 candidates from the W5-02 v2 run, inside a single transaction that is **rolled back**. So no decisions were kept, and none were made in Steve's name. The real reviews are his to make with `uv run review`.

What it shows, in order:

| Step | Candidate | Result |
|---|---|---|
| approve | 78, AC-0044 p95 ≤ 800 ms (OK, TESTABLE) | AC-0044-G1 in core, no note needed |
| approve without note | 79 (FLAGGED) | refused: needs a note |
| edit, adding "within 2 seconds" | 79 | BLOCKED: UNSOURCED_NUMBER 2 |
| edit, dropping "no order is created" | 79 | passes the re-check (EDITED) |
| approve with note | 79 | AC-0044-G2 in core |
| approve | 87, AC-0132 (BLOCKED) | refused: edit or reject |
| reject with reason | 87 | REJECTED |
| `rebuild-db` (same transaction) | n/a | both approved ACs restored, `AI_APPROVED`, each with its decision ID |
| `ac_gaps` for REQ-014 | n/a | AC-0044-G1 and -G2 listed as GAP with 0 tests (expected until W5-03) |
| REQ-014 version 2.3 → 2.4, `review stale` | n/a | 2 stale approvals |

Not caught: candidate 78 was approved **without a note**, although its own open question asks whether CR-027 has replaced the 800 ms target. `review show` displays open questions, but the gate doesn't require you to answer them, and `stale` only notices a change to the requirement's `version`. It doesn't notice a change request against the requirement.

## Output

```text
>> approve 78 (OK, TESTABLE)
   (23, 'AC-0044-G1')
>> approve 79 (FLAGGED) without note
   refused: approving needs a note (--note): check FLAGGED, classifier TESTABLE
>> edit 79 then= '... within 2 seconds'
   (24, [{'problem': 'UNSOURCED_NUMBER', 'detail': '2 is not in the cited text, requirement or AC'}])
>> edit 79 then= without the number
   (25, [])
>> approve 79 with note
   (26, 'AC-0044-G2')
>> approve 87 (BLOCKED)
   refused: candidate 87 is BLOCKED (UNSOURCED_NUMBER): edit it until it passes, or reject it
>> reject 87
   27
>> rebuild (drops and reloads core)
[('AC-0044-G1', 'AI_APPROVED', 'APPROVED', 'Demo reviewer', 23, 'Given the checkout API is under a load test using a representative tra'), ('AC-0044-G2', 'AI_APPROVED', 'APPROVED', 'Demo reviewer', 26, 'Given a customer submits checkout with a required customer data field ')]
>> ac_gaps for REQ-014
<class 'list'>
[('R26.10', 'REQ-014', 'P3', 'AC-0042', 'APPROVED', 'GAP', 0), ('R26.10', 'REQ-014', 'P3', 'AC-0043', 'APPROVED', 'GAP', 0), ('R26.10', 'REQ-014', 'P3', 'AC-0044', 'APPROVED', 'GAP', 0), ('R26.10', 'REQ-014', 'P3', 'AC-0044-G1', 'APPROVED', 'GAP', 0), ('R26.10', 'REQ-014', 'P3', 'AC-0044-G2', 'APPROVED', 'GAP', 0), ('R26.10', 'REQ-014', 'P3', 'AC-0045', 'DRAFT', 'NOT_READY', 0)]
>> requirement REQ-014 version 2.3 -> 2.4, then stale
#23 AC-0044-G1: approved on REQ-014 v2.3, now v2.4
#26 AC-0044-G2: approved on REQ-014 v2.3, now v2.4
2 stale approval(s)

Decisions:
  #27 2026-12-08 22:50 REJECT  candidate 87 by Demo reviewer (BLOCKED; REQ-041 v1.0)
      note: no refund latency target in any document; placeholder only
  #26 2026-12-08 22:50 APPROVE candidate 79 -> AC-0044-G2 by Demo reviewer (EDITED; REQ-014 v2.3)
      note: dropped 'no order is created': no passage states it (judge PARTIAL)
      @@ -1,3 +1,3 @@
       given: a customer submits checkout with a required customer data field missing or invalid, while applying a promotion under scenario 14
       when: the checkout validation error is shown
      -then: the UI shows specific guidance associated with the affected field and an error summary, and no order is created
      +then: the UI shows specific guidance associated with the affected field and an error summary
  #25 2026-12-08 22:50 EDIT    candidate 79 by Demo reviewer (EDITED; REQ-014 v2.3)
      @@ -1,3 +1,3 @@
       given: a customer submits checkout with a required customer data field missing or invalid, while applying a promotion under scenario 14
       when: the checkout validation error is shown
      -then: the UI shows specific guidance associated with the affected field within 2 seconds, and no order is created
      +then: the UI shows specific guidance associated with the affected field and an error summary
  #24 2026-12-08 22:50 EDIT    candidate 79 by Demo reviewer (BLOCKED; REQ-014 v2.3)
      @@ -1,3 +1,3 @@
       given: a customer submits checkout with a required customer data field missing or invalid, while applying a promotion under scenario 14
       when: the checkout validation error is shown
      -then: the UI shows specific guidance associated with the affected field and an error summary, and no order is created
      +then: the UI shows specific guidance associated with the affected field within 2 seconds, and no order is created
  #23 2026-12-08 22:50 APPROVE candidate 78 -> AC-0044-G1 by Demo reviewer (OK; REQ-014 v2.3)
```

## Script

```python
from types import SimpleNamespace as NS
from sqlalchemy import text
from delivery_assurance.db import get_engine
from delivery_assurance.review import approve, edit, reject, ReviewError
from delivery_assurance.review_cli import cmd_stale, history
from delivery_assurance.rebuild import rebuild
R = "Demo reviewer"
with get_engine().connect() as c:
    tx = c.begin()
    print(">> approve 78 (OK, TESTABLE)"); print("  ", approve(c, 78, R))
    print(">> approve 79 (FLAGGED) without note")
    try: approve(c, 79, R)
    except ReviewError as e: print("   refused:", e)
    print(">> edit 79 then= '... within 2 seconds'")
    print("  ", edit(c, 79, R, then="the UI shows specific guidance associated with the affected field within 2 seconds, and no order is created"))
    print(">> edit 79 then= without the number")
    print("  ", edit(c, 79, R, then="the UI shows specific guidance associated with the affected field and an error summary"))
    print(">> approve 79 with note"); print("  ", approve(c, 79, R, note="dropped 'no order is created': no passage states it (judge PARTIAL)"))
    print(">> approve 87 (BLOCKED)")
    try: approve(c, 87, R, note="x")
    except ReviewError as e: print("   refused:", e)
    print(">> reject 87"); print("  ", reject(c, 87, R, note="no refund latency target in any document; placeholder only"))
    print(">> rebuild (drops and reloads core)"); rebuild(c)
    print(c.execute(text("SELECT external_id, origin, status, approved_by, review_decision_id, left(criterion, 70) FROM acceptance_criterion WHERE origin <> 'HUMAN' ORDER BY id")).all())
    print(">> ac_gaps for REQ-014")
    print(c.execute(text(open('src/delivery_assurance/sql/ac_gaps.sql').read()), {"project": "REFERENCE", "release": None}).all().__class__)
    print([r for r in c.execute(text(open('src/delivery_assurance/sql/ac_gaps.sql').read()), {"project": "REFERENCE", "release": None}).all() if r.requirement == "REQ-014"])
    print(">> requirement REQ-014 version 2.3 -> 2.4, then stale")
    c.execute(text("UPDATE requirement SET version = '2.4' WHERE external_id = 'REQ-014'"))
    cmd_stale(c, None)
    history(c, None)
    tx.rollback()
```
