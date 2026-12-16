"""Review pages (W8-05): the queue of AI drafts, and one draft with what it rests on,
next to approve, reject and edit.

The pages decide nothing. What may be approved, and what needs a note, comes from
review.py and review_tests.py, the same code `uv run review` uses.
Process: docs/review-process.md, part A.
"""

from collections import Counter
from dataclasses import dataclass
from itertools import groupby
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from delivery_assurance.review import (FIELDS, ReviewError, State, approve, criterion_text, edit,
                                       load_state, reject)
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_queue import (ac_rows, decisions, item_ref, parse_item, stale_approvals,
                                             test_rows)
from delivery_assurance.review_tests import (EDITABLE, TestState, approve_test, edit_test,
                                             load_test, reject_test)
from delivery_assurance.test_evidence import resolve
from delivery_assurance.web import items
from delivery_assurance.web.core import (PROJECT, db, page, read_form, remember_reviewer,
                                         remembered_reviewer, reviewer_in, writer)
from delivery_assurance.web.drafting import run_summary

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
    def cited(self) -> list[str]:
        return self.state.cited_ids if self.kind == "test" else self.state.cited_chunk_ids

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


@dataclass
class Filters:
    """What the reviewer chose to see. It travels in the URL from draft to draft."""
    type: str = "all"
    check: str = "all"
    ac: str = "all"

    def keep(self, d: Draft) -> bool:
        return (self.type in ("all", d.kind) and self.check in ("all", d.state.check_status)
                and self.ac in ("all", d.state.source_ac))

    def url(self, path: str, **more) -> str:
        chosen = {k: v for k, v in vars(self).items() if v != "all"}
        query = urlencode(chosen | more)
        return f"{path}?{query}" if query else path


def waiting(conn: Connection) -> list[Draft]:
    """Every draft waiting for a decision, in the order the queue lists them."""
    ensure_review_tables(conn)
    drafts = [Draft("ac", load_state(conn, r["id"])) for r in ac_rows(conn)]
    drafts += [Draft("test", load_test(conn, r["id"])) for r in test_rows(conn)]
    return sorted(drafts, key=lambda d: d.state.source_ac)


@dataclass
class Place:
    """Where a draft stands among the ones the reviewer is working through."""
    position: int | None      # None: decided, from an older run, or outside the filters
    total: int
    previous: str | None      # both wrap around, so a skipped draft comes up again
    next: str | None


def place(conn: Connection, ref: str, filters: Filters) -> Place:
    drafts = waiting(conn)
    shown = [d.ref for d in drafts if filters.keep(d)]
    # Start from the whole queue: an edit can move a draft out of the filters it was opened with.
    at = next((i for i, d in enumerate(drafts) if d.ref == ref), len(drafts))
    others = [d.ref for d in drafts[at + 1:] + drafts[:at] if filters.keep(d)]
    return Place(shown.index(ref) + 1 if ref in shown else None, len(shown),
                 others[-1] if others else None, others[0] if others else None)


def just_recorded(conn: Connection, id_: int | None) -> dict | None:
    """The decision a redirect points at, with its draft's ref. An edit that was followed by
    another decision is old news."""
    for row in decisions(conn) if id_ else ():
        if row["id"] == id_:
            item = (("test", row["test_candidate_id"]) if row["test_candidate_id"]
                    else ("ac", row["candidate_id"]))
            newest = decisions(conn, item)[0]["id"] == id_
            return {**row, "ref": item_ref(*item)} if newest else None
    return None


@router.get("", response_class=HTMLResponse)
def queue(request: Request, filters: Filters = Depends(), recorded: int | None = None,
          drafted: int | None = None, conn: Connection = Depends(db)):
    """Drafts waiting for a decision, from each AC's latest generation run."""
    drafts = waiting(conn)
    shown = [d for d in drafts if filters.keep(d)]
    by_ac = {ac: list(group) for ac, group in groupby(shown, key=lambda d: d.state.source_ac)}
    title_ids = list(by_ac.keys()) + [d.state.requirement for d in shown]
    return page(request, "review_queue.html", conn, by_ac=by_ac, shown=len(shown), total=len(drafts),
                needs=Counter(d.needs for d in drafts), checks=CHECKS,
                acs=sorted({d.state.source_ac for d in drafts}),
                item_titles=items.titles(conn, title_ids, PROJECT),
                filters=filters, done=just_recorded(conn, recorded),
                made=run_summary(conn, drafted))


@router.get("/history", response_class=HTMLResponse)
def history(request: Request, conn: Connection = Depends(db)):
    """Every decision on every draft, newest first. The table is append-only."""
    ensure_review_tables(conn)
    return page(request, "review_history.html", conn, rows=decisions(conn))


@router.get("/stale", response_class=HTMLResponse)
def stale(request: Request, conn: Connection = Depends(db)):
    """Approvals made on another version of their requirement: the list `review stale` prints."""
    ensure_review_tables(conn)
    rows = stale_approvals(conn)
    title_ids = [r["external_id"] for r in rows] + [r["requirement"] for r in rows]
    return page(request, "review_stale.html", conn, rows=rows,
                item_titles=items.titles(conn, title_ids, PROJECT))


@router.get("/{ref}", response_class=HTMLResponse)
def draft(request: Request, ref: str, filters: Filters = Depends(), recorded: int | None = None,
          conn: Connection = Depends(db)):
    """One draft beside the AC, the passages it cites, its checks and its open questions."""
    return draft_page(request, conn, load_draft(conn, ref), filters, recorded=recorded)


# --- Recording a decision ----------------------------------------------------------

@router.post("/{ref}/decide", response_class=HTMLResponse)
def decide(request: Request, ref: str, filters: Filters = Depends(), form: dict = Depends(read_form),
           begin=Depends(writer), conn: Connection = Depends(db)):
    """Approve or reject, through the same functions as the command line. Then the next draft."""
    def act(tx: Connection, d: Draft, reviewer: str) -> int:
        if form.get("action") == "approve":
            return (approve_test if d.kind == "test" else approve)(tx, d.state.id, reviewer, note(form))[0]
        if form.get("action") == "reject":
            return (reject_test if d.kind == "test" else reject)(tx, d.state.id, reviewer, note(form))
        raise ReviewError("choose approve or reject")
    return record(request, ref, filters, form, begin, conn, act, advance=True)


@router.post("/{ref}/edit", response_class=HTMLResponse)
def edit_text(request: Request, ref: str, filters: Filters = Depends(), form: dict = Depends(read_form),
              begin=Depends(writer), conn: Connection = Depends(db)):
    """Save new text. The free checks run again; the draft still needs a decision."""
    def act(tx: Connection, d: Draft, reviewer: str) -> int:
        changes = changed_fields(d, form)
        return (edit_test if d.kind == "test" else edit)(tx, d.state.id, reviewer, note(form), **changes)[0]
    return record(request, ref, filters, form, begin, conn, act)


def note(form: dict) -> str | None:
    return form.get("note", "").strip() or None


def changed_fields(d: Draft, form: dict) -> dict:
    """Only what the reviewer really changed, so stray spaces don't count as an edit."""
    changes = {}
    for field in EDITABLE if d.kind == "test" else FIELDS:
        if field not in form:
            continue
        old, new = d.state.current[field], form[field].strip()
        if field == "steps":
            new = [" ".join(s.split()) for s in new.splitlines() if s.strip()]
            old_clean = [" ".join(s.split()) for s in old]
        else:
            old_clean = old.strip()
        if not new:
            raise ReviewError(f"{field.replace('_', ' ')} can't be empty")
        if new != old_clean:
            changes[field] = new
    return changes


def record(request: Request, ref: str, filters: Filters, form: dict, begin, conn: Connection, act,
           advance: bool = False) -> HTMLResponse:
    """Run one action in one transaction. Refused: the same page, with the reason and what was
    typed, and nothing written. Done: redirect, so reloading can't send the form twice. With
    `advance`, to the next waiting draft, or to the queue after the last one."""
    load_draft(conn, ref)     # an unknown draft is a 404, not a refusal
    target = ref
    if advance:               # found first: once decided, this draft has no place in the queue
        target = place(conn, ref, filters).next
    reviewer = reviewer_in(form)
    try:
        if not reviewer:
            raise ReviewError("enter your name, so the decision is on record as yours")
        with begin() as tx:
            lock(tx, ref)
            if form.get("seen") != last_decision(tx, ref):
                raise ReviewError("someone recorded a decision on this draft after you opened it. "
                                  "Read it again before deciding")
            decision = act(tx, load_draft(tx, ref), reviewer)
        response = RedirectResponse(
            filters.url(f"/review/{target}" if target else "/review", recorded=decision), status_code=303)
    except ReviewError as e:
        refused = str(e).replace(" (--note)", "")      # a command-line option; the page has a field
        response = draft_page(request, conn, load_draft(conn, ref), filters, refused=refused, form=form)
        response.status_code = 409
    remember_reviewer(response, reviewer)
    return response


def lock(conn: Connection, ref: str) -> None:
    """Two people deciding at once: the second waits, then sees the first one's decision."""
    kind, id_ = parse_item(ref)
    table = "test_candidate" if kind == "test" else "ac_candidate"
    conn.execute(text(f"SELECT 1 FROM {table} WHERE id = :id FOR UPDATE"), {"id": id_})


def last_decision(conn: Connection, ref: str) -> str:
    """What the reviewer had seen when the page was drawn: the newest decision's ID, or 0."""
    rows = decisions(conn, parse_item(ref))
    return str(rows[0]["id"] if rows else 0)


def draft_page(request: Request, conn: Connection, d: Draft, filters: Filters,
               recorded: int | None = None, refused: str | None = None, form: dict | None = None) -> HTMLResponse:
    s, form = d.state, form or {}
    history = decisions(conn, (d.kind, s.id))
    source = conn.execute(text("""
        SELECT a.criterion, a.status FROM acceptance_criterion a
        JOIN requirement r ON r.id = a.requirement_id JOIN project p ON p.id = r.project_id
        WHERE a.external_id = :ac AND p.key = :project"""),
        {"ac": s.source_ac, "project": s.project}).mappings().one_or_none()
    made = {"verdict": s.verdict, "reasons": []} if d.kind == "test" else dict(conn.execute(text(
        "SELECT verdict, classifier_reasons AS reasons FROM ac_candidate WHERE id = :id"),
        {"id": s.id}).mappings().one())
    req_title = items.titles(conn, [s.requirement], s.project).get(s.requirement, "")
    return page(request, "review_draft.html", conn, d=d, s=s, source=source, req_title=req_title,
                made=made, cited=d.cited,
                passages=resolve(conn, s.project, d.cited),
                history=history, seen=history[0]["id"] if history else 0, refused=refused, form=form,
                editing=request.url.path.endswith("/edit"),   # which form to refill after a refusal
                filters=filters, place=place(conn, d.ref, filters), done=just_recorded(conn, recorded),
                reviewer=form.get("reviewer") or remembered_reviewer(request))
