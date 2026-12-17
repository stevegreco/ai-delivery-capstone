"""The review gate for generated tests (W5-03, D6 and D7). Same rules as review.py's
ACs: every action is one review_decision row, approval and core insert are one
transaction, BLOCKED can't be approved, FLAGGED / edited / open questions need a note.

What is different, because an ACTIVE test closes a coverage gap (D7):
  - a placeholder in the expected result blocks approval. Without a known outcome
    nobody can say pass or fail, so the test must not count as coverage;
  - a placeholder in the setup or steps needs a note: a tester can choose that value.
"""

import difflib
import json
from dataclasses import dataclass

from sqlalchemy import Connection, insert, text

from delivery_assurance.review import ReviewError, requirement_version
from delivery_assurance.review_decision import ReviewDecision, ensure_review_tables
from delivery_assurance.review_graph import materialize_tests
from delivery_assurance.test_candidate import TestCandidate
from delivery_assurance.test_checks import check_api, has_placeholder, measured, test_text
from delivery_assurance.test_evidence import endpoint_sources, resolve

FIELDS = ("title", "test_type", "preconditions", "steps", "expected_result", "endpoint",
          "expected_status")
EDITABLE = ("title", "preconditions", "steps", "expected_result")


@dataclass
class TestState:
    """A generated test as the reviewer sees it now: its latest text and status."""
    __test__ = False
    id: int
    project: str
    requirement: str
    source_ac: str
    status: str
    original: dict
    current: dict
    check_status: str      # OK/FLAGGED/BLOCKED as generated; EDITED or BLOCKED after an edit
    problems: list
    original_problems: list   # from generation, before any edit
    verdict: dict | None
    test_values: list
    cited_ids: list[str]
    open_questions: list[str]
    edited: bool

    def blockers(self) -> list[str]:
        reasons = []
        if self.check_status == "BLOCKED":
            reasons.append("BLOCKED (" + ", ".join(p["problem"] for p in self.problems) + ")")
        if has_placeholder(self.current["expected_result"]):
            reasons.append("placeholder in the expected result: no way to tell pass from fail")
        return reasons

    def note_reasons(self) -> list[str]:
        reasons = []
        if self.edited:
            reasons.append("it was edited")
        elif self.check_status != "OK":
            reasons.append(f"check {self.check_status}")
        if has_placeholder("\n".join([self.current["preconditions"], *self.current["steps"]])):
            reasons.append("placeholder in the setup or steps")
        if self.open_questions:
            reasons.append(f"{len(self.open_questions)} open question(s) for the requirement owner")
        return reasons


def load_test(conn: Connection, test_id: int) -> TestState:
    ensure_review_tables(conn)
    c = conn.execute(text("""
        SELECT c.*, coalesce(g.answer->'open_questions', '[]') AS open_questions
        FROM test_candidate c JOIN grounded_output g ON g.id = c.grounded_output_id
        WHERE c.id = :id"""), {"id": test_id}).mappings().one_or_none()
    if c is None:
        raise ReviewError(f"test T{test_id} not found")
    edit_ = conn.execute(text("""
        SELECT after, check_status, problems FROM review_decision
        WHERE test_candidate_id = :id AND action = 'EDIT' ORDER BY id DESC LIMIT 1"""),
        {"id": test_id}).mappings().one_or_none()
    original = {f: c[f] for f in FIELDS}
    latest = edit_ or {"after": original, "check_status": c["check_status"], "problems": c["problems"]}
    return TestState(c["id"], c["project"], c["requirement"], c["source_ac"], c["status"], original,
                     latest["after"], latest["check_status"], latest["problems"], c["problems"], c["verdict"],
                     c["test_values"], list(c["cited_ids"]), list(c["open_questions"]),
                     edited=edit_ is not None)


def open_test(conn: Connection, test_id: int) -> TestState:
    state = load_test(conn, test_id)
    if state.status != "DRAFT":
        raise ReviewError(f"test T{test_id} is {state.status}, not DRAFT")
    return state


def test_diff(before: dict, after: dict) -> str | None:
    def lines(t: dict) -> list[str]:
        return [f"{f}: {t[f] if isinstance(t[f], str) else json.dumps(t[f])}"
                for f in FIELDS if f != "steps"] + [f"step: {s}" for s in t["steps"]]
    if before == after:
        return None
    return "\n".join(difflib.unified_diff(lines(before), lines(after), "before", "after", lineterm=""))


test_diff.__test__ = False  # not a pytest test, despite the name


# What recheck finds that new wording can't clear: citations and the status code aren't
# editable. UNKNOWN_ENDPOINT is left out, because it can also come from a path in the steps.
NOT_EDITABLE = frozenset({"NO_CITATION", "SOURCE_MISSING", "NOT_IN_PACK", "UNKNOWN_STATUS"})


def recheck(conn: Connection, state: TestState, after: dict) -> list[dict]:
    """The free checks, on edited text. A value the first check accepted as DERIVED stays
    accepted. The endpoint, status code and citations aren't editable, so a problem with
    one of those can only end in a rejection."""
    bodies = resolve(conn, state.project, state.cited_ids)
    found = [] if state.cited_ids else [("NO_CITATION", "test cites nothing")]
    found += [("SOURCE_MISSING", f"{i} no longer exists") for i in state.cited_ids if i not in bodies]
    if not after["steps"] or not all(s.strip() for s in after["steps"]) or not after["expected_result"].strip():
        found.append(("INCOMPLETE", "a test needs steps and an expected result"))
    bad_values = [p["detail"] for p in state.original_problems
                  if p["problem"] == "BAD_VALUE"]
    sourced = set().union(*(measured(b) for b in bodies.values()))
    for v in state.test_values:
        if v["source"] == "DERIVED" and not any(f"= {v['value']} (" in d for d in bad_values):
            sourced |= measured(v["value"])
    found += [("UNSOURCED_NUMBER", f"{n} is not in the cited text or a checked value")
              for n in sorted(measured(test_text(after), strip_placeholders=True) - sourced)]
    found += check_api(after, endpoint_sources(conn, state.project, ids=state.cited_ids))
    found += [(p["problem"], p["detail"]) for p in state.original_problems
              if p["problem"] == "NOT_IN_PACK"]
    return [{"problem": p, "detail": d} for p, d in found]


def record(conn: Connection, state: TestState, action: str, reviewer: str, **fields) -> int:
    return conn.execute(insert(ReviewDecision).values(
        item_type="test_candidate", test_candidate_id=state.id, action=action, reviewer=reviewer,
        before=state.current, requirement=state.requirement,
        requirement_version=requirement_version(conn, state), **fields)
        .returning(ReviewDecision.id)).scalar_one()


def set_status(conn: Connection, test_id: int, status: str) -> None:
    conn.execute(TestCandidate.__table__.update().where(TestCandidate.id == test_id)
                 .values(status=status))


def edit_test(conn: Connection, test_id: int, reviewer: str, note: str | None = None,
              **changes) -> tuple[int, list[dict]]:
    state = open_test(conn, test_id)
    changes = {f: v for f, v in changes.items() if v is not None}
    if unknown := set(changes) - set(EDITABLE):
        raise ReviewError(f"a test has no editable {', '.join(sorted(unknown))}")
    after = {**state.current, **changes}
    if (diff := test_diff(state.current, after)) is None:
        raise ReviewError("the edit changes nothing")
    problems = recheck(conn, state, after)
    return record(conn, state, "EDIT", reviewer, after=after, diff=diff, note=note, problems=problems,
                  check_status="BLOCKED" if problems else "EDITED"), problems


def reject_test(conn: Connection, test_id: int, reviewer: str, note: str) -> int:
    state = open_test(conn, test_id)
    if not (note or "").strip():
        raise ReviewError("a rejection needs a reason (--note)")
    decision = record(conn, state, "REJECT", reviewer, note=note, check_status=state.check_status,
                      problems=state.problems)
    set_status(conn, test_id, "REJECTED")
    return decision


def approve_test(conn: Connection, test_id: int, reviewer: str,
                 note: str | None = None) -> tuple[int, str]:
    """Approve the current text. Returns (decision id, new test's external ID)."""
    state = open_test(conn, test_id)
    if state.blockers():
        raise ReviewError(f"T{test_id} can't be approved: {'; '.join(state.blockers())}. "
                          "Edit it until it passes, or reject it")
    if state.note_reasons() and not (note or "").strip():
        raise ReviewError(f"approving needs a note (--note): {'; '.join(state.note_reasons())}")
    n = conn.execute(text("""
        SELECT count(*) FROM review_decision d JOIN test_candidate c ON c.id = d.test_candidate_id
        WHERE d.action = 'APPROVE' AND c.project = :p"""), {"p": state.project}).scalar_one()
    external_id = f"TC-G{n + 1:04d}"      # G for generated; its link is TR-G0001
    decision = record(conn, state, "APPROVE", reviewer, after=state.current, note=note,
                      diff=test_diff(state.original, state.current), external_id=external_id,
                      check_status=state.check_status, problems=state.problems)
    set_status(conn, test_id, "APPROVED")
    if materialize_tests(conn, decision) != 1:
        raise ReviewError(f"{state.source_ac} is not in core as an APPROVED AC: run rebuild-db first")
    return decision, external_id
