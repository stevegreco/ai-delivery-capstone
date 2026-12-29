"""Review pages (W8-05): the queue of AI drafts, and one draft with what it rests on,
then approve, reject or edit.

A reviewer has two jobs, and each has its own order: agree on what the system should do
(AC drafts), then check the tests drafted from an agreed AC. Drafts for a requirement that
blocks a release come first.

The pages decide nothing. What may be approved, and what needs a note, comes from
review.py and review_tests.py, the same code `uv run review` uses.
Process: docs/review-process.md, part A.
"""

from collections import Counter
from dataclasses import dataclass, field, replace
from itertools import groupby
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from delivery_assurance import review, review_tests
from delivery_assurance.review import (FIELDS, ReviewError, State, approve, edit,
                                       load_state, reject)
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_queue import (ac_rows, decisions, item_ref, parse_item,
                                             requested, requirement_standing, stale_approvals, test_rows)
from delivery_assurance.review_tests import (EDITABLE, TestState, approve_test, edit_test,
                                             load_test, reject_test)
from delivery_assurance.test_checks import has_placeholder
from delivery_assurance.test_evidence import resolve
from delivery_assurance.web import items
from delivery_assurance.web.core import (DRAFTING, PROJECT, db, label, page, read_form, remember_reviewer,
                                         remembered_reviewer, reviewer_in, working_in, writer)
from delivery_assurance.web.drafting import project_of, run_summary

router = APIRouter(prefix="/review")

# What a problem code means to a reviewer. An unknown code shows its own detail instead.
PROBLEMS = {
    "NO_CITATION": "It cites no source",
    "CHUNK_MISSING": "A source it cites no longer exists",
    "SOURCE_MISSING": "A source it cites no longer exists",
    "NOT_IN_PACK": "It cites a source the AI was never given",
    "UNSOURCED_NUMBER": "A number isn't in its sources",
    "BAD_VALUE": "A test value doesn't match its source",
    "UNKNOWN_ENDPOINT": "It uses an endpoint it doesn't cite",
    "UNKNOWN_STATUS": "Its status code isn't in the API spec",
    "INCOMPLETE": "It needs steps and an expected result",
}


@dataclass
class Draft:
    """One AC or test draft, in the shape both pages need."""
    kind: str                 # "ac" or "test"
    state: State | TestState
    standing: dict = field(default_factory=dict)   # its requirement's, from requirement_standing
    asked: bool = True        # someone asked for it in the app or from Claude; see review_queue.requested

    @property
    def ref(self) -> str:
        return item_ref(self.kind, self.state.id)

    @property
    def headline(self) -> str:
        """One line for the queue: a test's title, or what an AC says must happen."""
        if self.kind == "test":
            return self.state.current["title"]
        then = self.state.current["then"]
        return then[:1].upper() + then[1:]

    @property
    def cited(self) -> list[str]:
        return self.state.cited_ids if self.kind == "test" else self.state.cited_chunk_ids

    @property
    def in_the_way(self) -> list[str]:
        """Why it can't be approved as it stands, in plain words. The rules themselves are in
        review.approve and TestState.blockers."""
        found = []
        if self.state.check_status == "BLOCKED":
            found = [PROBLEMS.get(p["problem"], p["detail"]) for p in self.state.problems]
        if self.kind == "test" and has_placeholder(self.state.current["expected_result"]):
            found.append("The expected result has a placeholder")
        return list(dict.fromkeys(found))

    @property
    def verdict(self) -> str:
        """"ready" to decide, needs a "fix" first, or can only be "reject"ed."""
        if not self.in_the_way:
            return "ready"
        final = (review_tests if self.kind == "test" else review).NOT_EDITABLE
        stuck = self.state.check_status == "BLOCKED" and any(
            p["problem"] in final for p in self.state.problems)
        return "reject" if stuck else "fix"

    @property
    def why(self) -> str:
        """The line under the verdict in the queue."""
        if self.in_the_way:
            return self.in_the_way[0] + (", and editing can't change that" if self.verdict == "reject" else "")
        return {"FLAGGED": "The checks flagged it, so look closely",
                "EDITED": "Edited since the AI checked it"}.get(self.state.check_status, "Checks passed")

    def look_at(self, fact_check: dict | None) -> list[str]:
        """What to look at before approving: note_reasons() in plain words. Never empty when a
        note is needed."""
        s, found = self.state, []
        if s.edited:
            found.append("it was edited after the AI checked it")
        elif s.check_status == "FLAGGED":
            found.append({"PARTIAL": "the AI fact-check found it only partly supported",
                          "UNSUPPORTED": "the AI fact-check found it isn't supported"}.get(
                (fact_check or {}).get("verdict"), "the AI fact-check gave no answer"))
        if self.kind == "ac" and s.classifier_label != "TESTABLE":
            found.append(f"the AI rated it {label(s.classifier_label).lower()}" if s.classifier_label
                         else "the AI didn't rate how clear it is")
        if self.kind == "test" and has_placeholder("\n".join([s.current["preconditions"], *s.current["steps"]])):
            found.append("the setup or steps have a placeholder")
        if n := len(s.open_questions):       # last: the draft page links this one to the questions
            found.append(f"{n} question{'s are' if n > 1 else ' is'} still open")
        return found


def load_draft(conn: Connection, ref: str, project: str | None = None) -> Draft:
    """One draft of `project`, or of any project AI may draft for."""
    try:
        kind, id_ = parse_item(ref)
        state = load_test(conn, id_) if kind == "test" else load_state(conn, id_)
        if state.project not in ((project,) if project else DRAFTING):   # its IDs mean something else there
            raise ReviewError(f"draft {ref} belongs to {state.project}. Review it with `uv run review`")
        return Draft(kind, state, asked=ref.upper() in requested(conn, state.project))
    except (ValueError, ReviewError) as e:
        raise HTTPException(404, str(e)) from e


@dataclass
class Filters:
    """Which drafts the reviewer is working through: all, or one AC's (where a drafting run
    leads). It travels in the URL from draft to draft. Drafts nobody asked for in the app are
    apart, under `other`, unless one AC is named: then all of its drafts are here."""
    type: str = "all"
    ac: str = "all"
    other: str = ""

    def keep(self, d: Draft) -> bool:
        return self.type in ("all", d.kind) and self.ac in ("all", d.state.source_ac) and self.has(d)

    def has(self, d: Draft) -> bool:
        return self.ac != "all" or d.asked != bool(self.other)

    def around(self, d: Draft) -> "Filters":
        """For a draft opened by its own link: the list it is in."""
        return self if self.has(d) else replace(self, other="" if d.asked else "1")

    def url(self, path: str, **more) -> str:
        chosen = {k: v for k, v in vars(self).items() if v not in ("all", "")}
        query = urlencode(chosen | more)
        return f"{path}?{query}" if query else path


def waiting(conn: Connection, project: str = PROJECT) -> list[Draft]:
    """Every draft waiting for a decision. A requirement that blocks a release comes first,
    then by priority; a requirement's drafts stay together."""
    ensure_review_tables(conn)
    standing, asked = requirement_standing(conn, project), requested(conn, project)

    def draft(kind: str, state: State | TestState) -> Draft:
        return Draft(kind, state, standing.get(state.requirement, {}), item_ref(kind, state.id) in asked)

    drafts = [draft("ac", load_state(conn, r["id"])) for r in ac_rows(conn, project=project)]
    drafts += [draft("test", load_test(conn, r["id"])) for r in test_rows(conn, project=project)]
    return sorted(drafts, key=lambda d: (not d.standing.get("blocks"), d.standing.get("priority", "P9"),
                                         d.state.requirement, d.state.source_ac))


def by_requirement(drafts: list[Draft]) -> list[tuple[str, list[Draft]]]:
    """Drafts in queue order, grouped: a requirement's drafts are already together."""
    return [(req, list(g)) for req, g in groupby(drafts, key=lambda d: d.state.requirement)]


@dataclass
class Job:
    """One of the two kinds of decision, and the drafts waiting for it."""
    kind: str                 # "ac" or "test"
    drafts: list[Draft]

    @property
    def groups(self) -> list[tuple[str, list[Draft]]]:
        return by_requirement(self.drafts)

    @property
    def counts(self) -> Counter:
        return Counter(d.verdict for d in self.drafts)

    @property
    def unblocking(self) -> list[Draft]:
        """Tests for a requirement that blocks a release because it has no active test. An AC
        draft never unblocks anything itself. They sort first, so they are the first ones."""
        return [d for d in self.drafts if d.standing.get("blocks")] if self.kind == "test" else []


@dataclass
class Place:
    """Where a draft stands among the ones waiting for the same kind of decision."""
    position: int | None      # None: decided, from an older run, or outside the filters
    total: int
    previous: str | None      # both wrap around, so a skipped draft comes up again
    next: str | None
    drafts: list[Draft]       # the ones it stands among
    replaced: bool            # undecided, but a newer run's drafts wait instead


def place(conn: Connection, d: Draft, filters: Filters) -> Place:
    drafts = [x for x in waiting(conn, d.state.project) if x.kind == d.kind]
    near = [x for x in drafts if filters.keep(x)]
    shown = [x.ref for x in near]
    # Start from every draft of its kind: it may be outside the filters it was opened with.
    at = next((i for i, x in enumerate(drafts) if x.ref == d.ref), len(drafts))
    others = [x.ref for x in drafts[at + 1:] + drafts[:at] if filters.keep(x)]
    return Place(shown.index(d.ref) + 1 if d.ref in shown else None, len(shown),
                 others[-1] if others else None, others[0] if others else None, near,
                 d.state.status == "DRAFT" and at == len(drafts))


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
    """The two jobs, each with the drafts waiting for it, from each AC's latest generation run. It opens with
    the drafts people asked for; the others are one link away (W8-28)."""
    drafts = waiting(conn, working_in(request, conn, project_of(conn, filters.ac)))
    shown = [d for d in drafts if filters.keep(d)]
    jobs = [Job(kind, [d for d in shown if d.kind == kind]) for kind in ("ac", "test")]
    return page(request, "review_queue.html", conn, jobs=jobs, shown=len(shown),
                total=sum(filters.has(d) for d in drafts), others=sum(not d.asked for d in drafts), filters=filters, done=just_recorded(conn, recorded),
                made=run_summary(conn, drafted))


@router.get("/history", response_class=HTMLResponse)
def history(request: Request, conn: Connection = Depends(db)):
    """Every decision on every draft, newest first. The table is append-only."""
    ensure_review_tables(conn)
    rows = decisions(conn, project=working_in(request, conn))
    days = [(day, list(group)) for day, group in groupby(rows, key=lambda r: r["decided_at"].date())]
    return page(request, "review_history.html", conn, days=days, total=len(rows),
                counts=Counter(r["action"] for r in rows))


@router.get("/stale", response_class=HTMLResponse)
def stale(request: Request, conn: Connection = Depends(db)):
    """Approvals made on another version of their requirement: the list `review stale` prints."""
    ensure_review_tables(conn)
    project = working_in(request, conn)
    rows = stale_approvals(conn, project)
    title_ids = [r["external_id"] for r in rows] + [r["requirement"] for r in rows]
    return page(request, "review_stale.html", conn, rows=rows,
                item_titles=items.titles(conn, title_ids, project))


@router.get("/{ref}", response_class=HTMLResponse)
def draft(request: Request, ref: str, filters: Filters = Depends(), recorded: int | None = None,
          editing: bool = False, conn: Connection = Depends(db)):
    """One draft beside its evidence, then the decision. `editing` swaps its text for a form."""
    return draft_page(request, conn, load_draft(conn, ref), filters, recorded=recorded, editing=editing)


# --- Recording a decision ----------------------------------------------------------

@router.post("/{ref}/decide", response_class=HTMLResponse)
def decide(request: Request, ref: str, filters: Filters = Depends(), form: dict = Depends(read_form),
           begin=Depends(writer), conn: Connection = Depends(db)):
    """Approve or reject, through the same functions as the command line. Then the next draft."""
    return record(request, ref, filters, form, begin, conn, choose, advance=True)


@router.post("/{ref}/edit", response_class=HTMLResponse)
def edit_text(request: Request, ref: str, filters: Filters = Depends(), form: dict = Depends(read_form),
              begin=Depends(writer), conn: Connection = Depends(db)):
    """Save new text. The free checks run again; the draft still needs a decision."""
    return record(request, ref, filters, form, begin, conn, change)


def choose(tx: Connection, d: Draft, reviewer: str, form: dict) -> int:
    """Approve or reject, as the form says."""
    if form.get("action") == "approve":
        return (approve_test if d.kind == "test" else approve)(tx, d.state.id, reviewer, note(form))[0]
    if form.get("action") == "reject":
        return (reject_test if d.kind == "test" else reject)(tx, d.state.id, reviewer, note(form))
    raise ReviewError("choose approve or reject")


def change(tx: Connection, d: Draft, reviewer: str, form: dict) -> int:
    """Save the text in the form."""
    changes = changed_fields(d, form)
    return (edit_test if d.kind == "test" else edit)(tx, d.state.id, reviewer, note(form), **changes)[0]


def save_decision(ref: str, form: dict, begin, act, project: str | None = None) -> int:
    """Every decision on a draft is recorded here, from the app or from Claude: `act` is choose or change. One transaction on a locked
    draft. ReviewError: refused, and nothing was written."""
    reviewer = reviewer_in(form)
    if not reviewer:
        raise ReviewError("enter your name, so the decision is on record as yours")
    with begin() as tx:
        lock(tx, ref)
        if form.get("seen") != last_decision(tx, ref):
            raise ReviewError("someone recorded a decision on this draft after you opened it. "
                              "Read it again before deciding")
        return act(tx, load_draft(tx, ref, project), reviewer, form)


def why_refused(e: ReviewError) -> str:
    return str(e).replace(" (--note)", "")      # a command-line option; the page has a field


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
    `advance`, to the next waiting draft of the same kind, or to the queue after the last one."""
    opened = load_draft(conn, ref)     # an unknown draft is a 404, not a refusal
    filters = filters.around(opened)
    target = ref
    if advance:               # found first: once decided, this draft has no place in the queue
        target = place(conn, opened, filters).next
    try:
        decision = save_decision(ref, form, begin, act)
        response = RedirectResponse(
            filters.url(f"/review/{target}" if target else "/review", recorded=decision), status_code=303)
    except ReviewError as e:
        response = draft_page(request, conn, load_draft(conn, ref), filters, refused=why_refused(e), form=form,
                              editing=request.url.path.endswith("/edit"))
        response.status_code = 409
    remember_reviewer(response, reviewer_in(form))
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


def facts(conn: Connection, d: Draft) -> dict:
    """What a draft rests on, for a page or a view in Claude that shows it."""
    s, history = d.state, decisions(conn, (d.kind, d.state.id))
    source = conn.execute(text("""
        SELECT a.criterion, a.status FROM acceptance_criterion a
        JOIN requirement r ON r.id = a.requirement_id JOIN project p ON p.id = r.project_id
        WHERE a.external_id = :ac AND p.key = :project"""),
        {"ac": s.source_ac, "project": s.project}).mappings().one_or_none()
    made = {"verdict": s.verdict, "reasons": []} if d.kind == "test" else dict(conn.execute(text(
        "SELECT verdict, classifier_reasons AS reasons FROM ac_candidate WHERE id = :id"),
        {"id": s.id}).mappings().one())
    return {"d": d, "s": s, "source": source, "made": made, "cited": d.cited,
            "req_title": items.titles(conn, [s.requirement], s.project).get(s.requirement, ""),
            "passages": resolve(conn, s.project, d.cited), "history": history,
            "seen": history[0]["id"] if history else 0, "look_at": d.look_at(made["verdict"])}


def draft_page(request: Request, conn: Connection, d: Draft, filters: Filters,
               recorded: int | None = None, refused: str | None = None, form: dict | None = None,
               editing: bool = False) -> HTMLResponse:
    s, form, filters = d.state, form or {}, filters.around(d)
    working_in(request, conn, s.project)
    d.standing = requirement_standing(conn, s.project).get(s.requirement, {})
    return page(request, "review_draft.html", conn, **facts(conn, d), refused=refused, form=form,
                editing=editing and s.status == "DRAFT" and d.verdict != "reject",
                filters=filters, place=place(conn, d, filters), done=just_recorded(conn, recorded),
                reviewer=form.get("reviewer") or remembered_reviewer(request))
