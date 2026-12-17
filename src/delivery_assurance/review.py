"""The human review gate (W5-04): approve, edit or reject generated AC candidates.

    from delivery_assurance.review import approve, edit, reject
    approve(conn, 42, reviewer="Steve Greco", note="FLAGGED: judge missed DOC-04 §4")

Rules (decisions D2-D5, 2026-12-08):
  - Every action writes one review_decision row. Nothing is updated in place
    except ac_candidate.status, which mirrors the final decision for listing.
  - APPROVE inserts the candidate's current text into acceptance_criterion as
    AI_APPROVED / APPROVED, next to the AC it rewrites (D3). The insert and the
    decision are one transaction: no AC without its decision, no decision
    without its AC.
  - A BLOCKED text can't be approved: reject it, or edit it until it passes.
  - A note is required to approve anything that wasn't both judged SUPPORTED
    and classified TESTABLE: FLAGGED, a non-TESTABLE label, or an edited text
    (the judge and the classifier never saw an edit). It is also required when
    the generation run left open questions for the requirement owner, so the
    reviewer says how they were settled (decision 2026-12-08: AC-0044's 800 ms
    candidate passed every check while asking whether CR-027 replaced 800 ms).
  - EDIT re-runs the free deterministic checks on the new text (D5): it must
    still cite something, and every number must be in the cited chunks, the
    requirement or the AC it rewrites. No LLM call.
"""

import difflib
import subprocess
from dataclasses import dataclass

from sqlalchemy import Connection, insert, text

from delivery_assurance.ac_candidate import AcCandidate
from delivery_assurance.ac_generation import load_target, numbers_in
from delivery_assurance.review_decision import ReviewDecision, ensure_review_tables
from delivery_assurance.review_graph import materialize

FIELDS = ("given", "when", "then")


class ReviewError(Exception):
    """An action the gate refuses. Nothing was written."""


def default_reviewer() -> str:
    """git config user.name; the CLI's --reviewer overrides it."""
    name = subprocess.run(["git", "config", "user.name"], capture_output=True,
                          text=True).stdout.strip()
    if not name:
        raise ReviewError("No reviewer: set git config user.name or pass --reviewer")
    return name


def criterion_text(gwt: dict) -> str:
    """Same shape as ac_generation.Candidate.text."""
    return f"Given {gwt['given']}, when {gwt['when']}, then {gwt['then']}."


def gwt_diff(before: dict, after: dict) -> str | None:
    """Unified diff, one line per field; None when nothing changed."""
    lines = lambda d: [f"{f}: {d[f]}" for f in FIELDS]  # noqa: E731
    if lines(before) == lines(after):
        return None
    return "\n".join(difflib.unified_diff(lines(before), lines(after), "before", "after",
                                          lineterm=""))


# --- Where a candidate stands --------------------------------------------------

@dataclass
class State:
    """A candidate as the reviewer sees it now: its latest text and status."""
    id: int
    project: str
    requirement: str
    source_ac: str
    status: str            # DRAFT, APPROVED or REJECTED
    original: dict         # {given, when, then} as generated
    current: dict          # the latest edit, or the original
    check_status: str      # OK/FLAGGED/BLOCKED as generated; EDITED or BLOCKED after an edit
    problems: list
    classifier_label: str | None
    cited_chunk_ids: list[str]
    edited: bool
    open_questions: list[str]   # from the run that generated it; shared by its candidates

    def note_reasons(self) -> list[str]:
        """Why approving needs a note; empty when it doesn't."""
        reasons = []
        if self.edited:
            reasons.append("it was edited")
        if self.check_status != "OK" or self.classifier_label != "TESTABLE":
            reasons.append(f"check {self.check_status}, classifier {self.classifier_label}")
        if self.open_questions:
            reasons.append(f"{len(self.open_questions)} open question(s) for the requirement owner")
        return reasons

    @property
    def needs_note(self) -> bool:
        return bool(self.note_reasons())


def load_state(conn: Connection, candidate_id: int) -> State:
    ensure_review_tables(conn)
    c = conn.execute(text("""
        SELECT c.*, coalesce(g.answer->'open_questions', '[]') AS open_questions
        FROM ac_candidate c JOIN grounded_output g ON g.id = c.grounded_output_id
        WHERE c.id = :id"""),
                     {"id": candidate_id}).mappings().one_or_none()
    if c is None:
        raise ReviewError(f"candidate {candidate_id} not found")
    last_edit = conn.execute(text("""
        SELECT after, check_status, problems FROM review_decision
        WHERE item_type = 'ac_candidate' AND candidate_id = :id AND action = 'EDIT'
        ORDER BY id DESC LIMIT 1"""), {"id": candidate_id}).mappings().one_or_none()
    original = {f: c[f] for f in FIELDS}
    return State(
        id=c["id"], project=c["project"], requirement=c["requirement"],
        source_ac=c["source_ac"], status=c["status"], original=original,
        current=last_edit["after"] if last_edit else original,
        check_status=last_edit["check_status"] if last_edit else c["check_status"],
        problems=last_edit["problems"] if last_edit else c["problems"],
        classifier_label=c["classifier_label"], cited_chunk_ids=list(c["cited_chunk_ids"]),
        open_questions=list(c["open_questions"]),
        edited=last_edit is not None)


# --- Deterministic re-check of an edited text (D5) -----------------------------

# What recheck finds that new wording can't clear: citations aren't editable.
NOT_EDITABLE = frozenset({"NO_CITATION", "CHUNK_MISSING"})


def recheck(conn: Connection, state: State, gwt: dict) -> list[dict]:
    """W5-02's citation and number checks, applied to the reviewer's text.
    Same problem shape as ac_candidate.problems."""
    problems = []
    if not state.cited_chunk_ids:
        problems.append({"problem": "NO_CITATION", "detail": "candidate cites nothing"})
    bodies = dict(conn.execute(text("SELECT chunk_id, body FROM doc_chunk "
                                    "WHERE chunk_id = ANY(:ids)"),
                               {"ids": state.cited_chunk_ids}).all())
    for missing in sorted(set(state.cited_chunk_ids) - set(bodies)):
        problems.append({"problem": "CHUNK_MISSING",
                         "detail": f"{missing} is no longer in the index"})
    target = load_target(conn, state.source_ac, state.project)
    sourced = numbers_in(target.ac_text) | numbers_in(target.requirement_block)
    sourced = sourced.union(*(numbers_in(b) for b in bodies.values()))
    for number in sorted(numbers_in(criterion_text(gwt), strip_placeholders=True) - sourced):
        problems.append({"problem": "UNSOURCED_NUMBER",
                         "detail": f"{number} is not in the cited text, requirement or AC"})
    return problems


# --- Actions -------------------------------------------------------------------

def requirement_version(conn: Connection, state: State) -> str | None:
    return conn.execute(text("""
        SELECT r.version FROM requirement r JOIN project p ON p.id = r.project_id
        WHERE p.key = :project AND r.external_id = :req"""),
        {"project": state.project, "req": state.requirement}).scalar_one_or_none()


def record(conn: Connection, state: State, action: str, reviewer: str, **fields) -> int:
    return conn.execute(insert(ReviewDecision).values(
        item_type="ac_candidate", candidate_id=state.id, action=action, reviewer=reviewer,
        before=state.current, requirement=state.requirement,
        requirement_version=requirement_version(conn, state), **fields)
        .returning(ReviewDecision.id)).scalar_one()


def open_state(conn: Connection, candidate_id: int) -> State:
    state = load_state(conn, candidate_id)
    if state.status != "DRAFT":
        raise ReviewError(f"candidate {candidate_id} is already {state.status}")
    return state


def edit(conn: Connection, candidate_id: int, reviewer: str, note: str | None = None,
         **changes: str) -> tuple[int, list[dict]]:
    """Record new text for any of given/when/then. Returns (decision id, problems)."""
    state = open_state(conn, candidate_id)
    changes = {f: v for f, v in changes.items() if v is not None}
    if unknown := set(changes) - set(FIELDS):
        raise ReviewError(f"unknown fields: {sorted(unknown)}")
    after = {**state.current, **changes}
    diff = gwt_diff(state.current, after)
    if diff is None:
        raise ReviewError("the edit changes nothing")
    problems = recheck(conn, state, after)
    decision_id = record(conn, state, "EDIT", reviewer, after=after, diff=diff, note=note,
                         check_status="BLOCKED" if problems else "EDITED", problems=problems)
    return decision_id, problems


def reject(conn: Connection, candidate_id: int, reviewer: str, note: str) -> int:
    state = open_state(conn, candidate_id)
    if not (note or "").strip():
        raise ReviewError("a rejection needs a reason (--note)")
    decision_id = record(conn, state, "REJECT", reviewer, note=note,
                         check_status=state.check_status, problems=state.problems)
    set_status(conn, state.id, "REJECTED")
    return decision_id


def approve(conn: Connection, candidate_id: int, reviewer: str,
            note: str | None = None) -> tuple[int, str]:
    """Approve the current text. Returns (decision id, new AC external ID)."""
    state = open_state(conn, candidate_id)
    if state.check_status == "BLOCKED":
        raise ReviewError(f"candidate {candidate_id} is BLOCKED "
                          f"({', '.join(p['problem'] for p in state.problems)}): "
                          "edit it until it passes, or reject it")
    if state.needs_note and not (note or "").strip():
        raise ReviewError(f"approving needs a note (--note): {'; '.join(state.note_reasons())}")
    external_id = next_external_id(conn, state)
    decision_id = record(conn, state, "APPROVE", reviewer, after=state.current,
                         diff=gwt_diff(state.original, state.current), note=note,
                         check_status=state.check_status, problems=state.problems,
                         external_id=external_id)
    set_status(conn, state.id, "APPROVED")
    if materialize(conn, decision_id) != 1:
        raise ReviewError(f"{state.requirement} or {state.source_ac} is not in core: "
                          "run rebuild-db first")
    return decision_id, external_id


def next_external_id(conn: Connection, state: State) -> str:
    """AC-0044-G1, -G2, ...: G for generated, numbered per source AC."""
    n = conn.execute(text("""
        SELECT count(*) FROM review_decision d JOIN ac_candidate c ON c.id = d.candidate_id
        WHERE d.action = 'APPROVE' AND c.project = :project AND c.source_ac = :ac"""),
        {"project": state.project, "ac": state.source_ac}).scalar_one()
    return f"{state.source_ac}-G{n + 1}"


def set_status(conn: Connection, candidate_id: int, status: str) -> None:
    conn.execute(AcCandidate.__table__.update().where(AcCandidate.id == candidate_id)
                 .values(status=status))
