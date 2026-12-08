# W5-04 demo: the human review gate (2026-12-08)

The demo makes no LLM calls. It runs one script (below) on the 26 candidates from the W5-02 v2 run, inside a single transaction that is **rolled back**. So no decisions were kept, and none were made in Steve's name. The real reviews are his to make with `uv run review`.

What it shows, in order:

| Step | Candidate | Result |
|---|---|---|
| approve without note | 78, AC-0044 p95 ≤ 800 ms (OK, TESTABLE, 4 open questions) | refused: open questions need a note |
| approve with note | 78 | AC-0044-G1 in core |
| approve without note | 79 (FLAGGED) | refused: needs a note |
| edit, adding "within 2 seconds" | 79 | BLOCKED: UNSOURCED_NUMBER 2 |
| edit, dropping "no order is created" | 79 | passes the re-check (EDITED) |
| approve with note | 79 | AC-0044-G2 in core |
| approve | 87, AC-0132 (BLOCKED) | refused: edit or reject |
| reject with reason | 87 | REJECTED |
| `rebuild-db` (same transaction) | n/a | both approved ACs restored, `AI_APPROVED`, each with its decision ID |
| `ac_gaps` for REQ-014 | n/a | AC-0044-G1 and -G2 listed as GAP with 0 tests (expected until W5-03) |
| REQ-014 version 2.3 → 2.4, `review stale` | n/a | 2 stale approvals |

Change after the first run: candidate 78 used to go through **without a note**, although its own open question asks whether CR-027 replaced the 800 ms target. Steve's decision (2026-12-08): open questions from the generation run also require a note. As a result, none of the 26 current candidates can be approved without one, because every run left open questions.

Still not caught: `review stale` only notices a change to the requirement's `version`. It doesn't notice a change request against the requirement (W6-01).

## Output

```text
>> approve 78 (OK, TESTABLE, 4 open questions) without note
   refused: approving needs a note (--note): 4 open question(s) for the requirement owner
>> approve 78 with note
   (53, 'AC-0044-G1')
>> approve 79 (FLAGGED) without note
   refused: approving needs a note (--note): check FLAGGED, classifier TESTABLE; 4 open question(s) for the requirement owner
>> edit 79 then= '... within 2 seconds'
   (54, [{'problem': 'UNSOURCED_NUMBER', 'detail': '2 is not in the cited text, requirement or AC'}])
>> edit 79 then= without the number
   (55, [])
>> approve 79 with note
   (56, 'AC-0044-G2')
>> approve 87 (BLOCKED)
   refused: candidate 87 is BLOCKED (UNSOURCED_NUMBER): edit it until it passes, or reject it
>> reject 87
   57
>> rebuild (drops and reloads core)
[('AC-0044-G1', 'AI_APPROVED', 'APPROVED', 'Demo reviewer', 53, 'Given the checkout API is under a load test using a representative tra'), ('AC-0044-G2', 'AI_APPROVED', 'APPROVED', 'Demo reviewer', 56, 'Given a customer submits checkout with a required customer data field ')]
>> ac_gaps for REQ-014
[('R26.10', 'REQ-014', 'P3', 'AC-0042', 'APPROVED', 'GAP', 0), ('R26.10', 'REQ-014', 'P3', 'AC-0043', 'APPROVED', 'GAP', 0), ('R26.10', 'REQ-014', 'P3', 'AC-0044', 'APPROVED', 'GAP', 0), ('R26.10', 'REQ-014', 'P3', 'AC-0044-G1', 'APPROVED', 'GAP', 0), ('R26.10', 'REQ-014', 'P3', 'AC-0044-G2', 'APPROVED', 'GAP', 0), ('R26.10', 'REQ-014', 'P3', 'AC-0045', 'DRAFT', 'NOT_READY', 0)]
>> requirement REQ-014 version 2.3 -> 2.4, then stale
#53 AC-0044-G1: approved on REQ-014 v2.3, now v2.4
#56 AC-0044-G2: approved on REQ-014 v2.3, now v2.4
2 stale approval(s)

Decisions:
  #57 2026-12-08 22:54 REJECT  candidate 87 by Demo reviewer (BLOCKED; REQ-041 v1.0)
      note: no refund latency target in any document; placeholder only
  #56 2026-12-08 22:54 APPROVE candidate 79 -> AC-0044-G2 by Demo reviewer (EDITED; REQ-014 v2.3)
      note: dropped 'no order is created': no passage states it (judge PARTIAL)
      @@ -1,3 +1,3 @@
       given: a customer submits checkout with a required customer data field missing or invalid, while applying a promotion under scenario 14
       when: the checkout validation error is shown
      -then: the UI shows specific guidance associated with the affected field and an error summary, and no order is created
      +then: the UI shows specific guidance associated with the affected field and an error summary
  #55 2026-12-08 22:54 EDIT    candidate 79 by Demo reviewer (EDITED; REQ-014 v2.3)
      @@ -1,3 +1,3 @@
       given: a customer submits checkout with a required customer data field missing or invalid, while applying a promotion under scenario 14
       when: the checkout validation error is shown
      -then: the UI shows specific guidance associated with the affected field within 2 seconds, and no order is created
      +then: the UI shows specific guidance associated with the affected field and an error summary
  #54 2026-12-08 22:54 EDIT    candidate 79 by Demo reviewer (BLOCKED; REQ-014 v2.3)
      @@ -1,3 +1,3 @@
       given: a customer submits checkout with a required customer data field missing or invalid, while applying a promotion under scenario 14
       when: the checkout validation error is shown
      -then: the UI shows specific guidance associated with the affected field and an error summary, and no order is created
      +then: the UI shows specific guidance associated with the affected field within 2 seconds, and no order is created
  #53 2026-12-08 22:54 APPROVE candidate 78 -> AC-0044-G1 by Demo reviewer (OK; REQ-014 v2.3)
      note: CR-027: confirm with the NFR owner before release; 800 ms is the last stated target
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
    print(">> approve 78 (OK, TESTABLE, 4 open questions) without note")
    try: approve(c, 78, R)
    except ReviewError as e: print("   refused:", e)
    print(">> approve 78 with note"); print("  ", approve(c, 78, R, note="CR-027: confirm with the NFR owner before release; 800 ms is the last stated target"))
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
    print([r for r in c.execute(text(open('src/delivery_assurance/sql/ac_gaps.sql').read()), {"project": "REFERENCE", "release": None}).all() if r.requirement == "REQ-014"])
    print(">> requirement REQ-014 version 2.3 -> 2.4, then stale")
    c.execute(text("UPDATE requirement SET version = '2.4' WHERE external_id = 'REQ-014'"))
    cmd_stale(c, None)
    history(c, None)
    tx.rollback()
```
