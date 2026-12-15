"""Review pages (W8-05): the queue of AI drafts, and one draft with what it rests on.

The pages decide nothing. What may be approved, and what needs a note, comes from
review.py and review_tests.py, the same code `uv run review` uses.
Process: docs/review-process.md, part A.
"""

from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import Connection, text

from delivery_assurance.review import ReviewError, State, criterion_text, load_state
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_queue import ac_rows, decisions, item_ref, parse_item, test_rows
from delivery_assurance.review_tests import TestState, load_test
from delivery_assurance.test_evidence import resolve
from delivery_assurance.web.core import db, page

router = APIRouter(prefix="/review")

CHECKS = ("OK", "FLAGGED", "BLOCKED", "EDITED")


@dataclass
class Draft:
    """One AC or test draft, in the shape both pages need."""
    kind: str                 # "ac" or "test"
    state: State | TestState

    @property
    def ref(self) -> str:
        return item_ref(self.kind, self.state.id)

    @property
    def title(self) -> str:
        return self.state.current["title"] if self.kind == "test" else criterion_text(self.state.current)

    @property
    def type(self) -> str:
        return self.state.current["test_type"] if self.kind == "test" else "AC"

    @property
    def blockers(self) -> list[str]:
        """Why it can't be approved as it stands."""
        if self.kind == "test":
            return self.state.blockers()
        if self.state.check_status == "BLOCKED":
            return ["BLOCKED (" + ", ".join(p["problem"] for p in self.state.problems) + ")"]
        return []

    @property
    def needs(self) -> str:
        """What stands between this draft and approval, in two or three words."""
        if self.blockers:
            return "Edit or reject"
        return "A note" if self.state.note_reasons() else "Nothing"


def load_draft(conn: Connection, ref: str) -> Draft:
    try:
        kind, id_ = parse_item(ref)
        return Draft(kind, load_test(conn, id_) if kind == "test" else load_state(conn, id_))
    except (ValueError, ReviewError) as e:
        raise HTTPException(404, str(e)) from e


@router.get("", response_class=HTMLResponse)
def queue(request: Request, type: str = "all", check: str = "all", ac: str = "all",
          conn: Connection = Depends(db)):
    """Drafts waiting for a decision, from each AC's latest generation run."""
    ensure_review_tables(conn)
    drafts = [Draft("ac", load_state(conn, r["id"])) for r in ac_rows(conn)]
    drafts += [Draft("test", load_test(conn, r["id"])) for r in test_rows(conn)]
    shown = [d for d in drafts if type in ("all", d.kind) and check in ("all", d.state.check_status)
             and ac in ("all", d.state.source_ac)]
    return page(request, "review_queue.html", drafts=shown, total=len(drafts), checks=CHECKS,
                acs=sorted({d.state.source_ac for d in drafts}),
                chosen={"type": type, "check": check, "ac": ac})


@router.get("/{ref}", response_class=HTMLResponse)
def draft(request: Request, ref: str, conn: Connection = Depends(db)):
    """One draft beside the AC, the passages it cites, its checks and its open questions."""
    return draft_page(request, conn, load_draft(conn, ref))


def draft_page(request: Request, conn: Connection, d: Draft, **context) -> HTMLResponse:
    s = d.state
    source = conn.execute(text("""
        SELECT a.criterion, a.status FROM acceptance_criterion a
        JOIN requirement r ON r.id = a.requirement_id JOIN project p ON p.id = r.project_id
        WHERE a.external_id = :ac AND p.key = :project"""),
        {"ac": s.source_ac, "project": s.project}).mappings().one_or_none()
    cited = s.cited_ids if d.kind == "test" else s.cited_chunk_ids
    made = {"verdict": s.verdict, "reasons": []} if d.kind == "test" else dict(conn.execute(text(
        "SELECT verdict, classifier_reasons AS reasons FROM ac_candidate WHERE id = :id"),
        {"id": s.id}).mappings().one())
    return page(request, "review_draft.html", d=d, s=s, source=source, made=made, cited=cited,
                passages=resolve(conn, s.project, cited),
                history=decisions(conn, (d.kind, s.id)), **context)
