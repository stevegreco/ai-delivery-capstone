"""Guided pages that lead to a decision (W8-17): Now, Decide, drafting, accepted risk and what was
decided.

Thin, like the Records pages. reviews.save_decision, drafting_runs.start and risk_acceptance.record
do the work and keep every guard; these only choose what to show and where to go next.
"""

import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, select, text

from delivery_assurance import risk_acceptance
from delivery_assurance.drafting_runs import CANDIDATES, STEPS, Refused, ask_to_stop, latest_run, runs_going, start
from delivery_assurance.readiness import assess
from delivery_assurance.review import ReviewError
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_queue import decisions
from delivery_assurance.risk_acceptance import AcceptanceError
from delivery_assurance.traceability import run_sql
from delivery_assurance.web import drafting, items, reasons, reviews
from delivery_assurance.web.core import (DRAFTING, PROJECT, chosen_release, db, engine, in_project, known_project, last_project,
                                         page, read_form, release_or_404, remember_reviewer, remembered_reviewer,
                                         reviewer_in, templates, writer)
from delivery_assurance.web.guided.next_steps import YOU, can_accept, find_work, path_of
from delivery_assurance.web.guided.shell import DECISION, PREFIX, address, drafting_project, show, story_address

router = APIRouter()

RULE_WORDS = {      # what needs a look, once nothing blocks
    "UNCOVERED_P1": ("important requirement has no active test", "important requirements have no active test"),
    "CRITERION_NOT_TESTED": ("approved criterion has no active test", "approved criteria have no active test"),
    "LATEST_RUN_FAIL": ("test failed its last run", "tests failed their last run"),
    "LATEST_RUN_BLOCKED": ("test couldn't finish its last run", "tests couldn't finish their last run"),
    "LATEST_RUN_NOT_RUN": ("test hasn't run in this release", "tests haven't run in this release"),
    "STALE_TEST": ("passing test may be out of date", "passing tests may be out of date"),
    "NO_SCOPE": ("release has nothing in scope", "releases have nothing in scope")}


# --- Which release ----------------------------------------------------------------

@router.get("/guided", include_in_schema=False)
def front_door(request: Request, conn: Connection = Depends(db)):
    """The release opened last, or the list to pick one from."""
    project = last_project(request, conn)
    release = chosen_release(request, project)
    known = {r["release"] for r in run_sql(conn, "releases", project=project)}
    return RedirectResponse(address(project, release) if release in known else f"/guided/p/{project}")


@router.get("/guided/p/{project}", response_class=HTMLResponse)
def pick_release(request: Request, project: str = Depends(known_project), conn: Connection = Depends(db)):
    """Every release with its decision. The rules' answer, never a second one."""
    found = [(r["release"], assess(conn, r["release"], project)) for r in run_sql(conn, "releases", project=project)]
    others = conn.execute(text("SELECT key, name FROM project WHERE key <> :key ORDER BY id"), {"key": project})
    return page(request, "guided/pick.html", conn, records=in_project("/releases", project), at="", story="", start="/guided/p",
                releases=[(name, DECISION[r.decision], sum(x["impact"] == "BLOCKED" for x in r.reasons))
                          for name, r in found], others=others.all())


# --- Now --------------------------------------------------------------------------

@router.get(PREFIX, response_class=HTMLResponse)
def now(request: Request, release: str, skip: str = "", recorded: int | None = None, accepted: str = "",
        project: str = Depends(known_project), conn: Connection = Depends(db), begin=Depends(writer)):
    """Where the release stands, and one thing to do next."""
    return now_page(request, conn, begin, release, skip, recorded, accepted)


def now_page(request: Request, conn: Connection, begin, release: str, skip: str = "", recorded: int | None = None,
             accepted: str = "", refused: str = "") -> HTMLResponse:
    project = request.state.project.key
    result = release_or_404(conn, release, project)
    going = going_runs(begin, project) if project in DRAFTING else {}
    work = find_work(conn, result, project)
    todo = work.blocking or work.mine      # what only needs a look waits until nothing blocks
    skipped = [s for s in skip.split(",") if any(s == x.requirement for x in todo)]
    if len(skipped) == len(todo):
        skipped = []                       # all of them: start again from the first
    step = next((s for s in todo if s.requirement not in skipped), None)
    return show(request, "now", conn, release, result=result, records=in_project(f"/releases/{release}", project),
                work=work, todo=todo, step=step, later=[s for s in work.mine if s not in todo], position=todo.index(step) if step else 0,
                skip_to=",".join([*skipped, step.requirement]) if step and len(todo) > 1 else "",
                run=going.get((step.writes, step.ac)) if step else None,
                seen=latest_run(conn, step.writes, step.ac, project) if step and step.writes else 0,
                done=reviews.just_recorded(conn, recorded), rule_words=RULE_WORDS, can_accept=can_accept,
                loose=loose_drafts(conn, release, project, work) if not todo else [],
                newly_accepted=next((a for (_, item), a in risk_acceptance.current(conn, release, project).items()
                                     if item == accepted), None),
                drafting=project in DRAFTING, refused=refused, status=409 if refused else 200)


def loose_drafts(conn: Connection, release: str, project: str, work) -> list:
    """Test drafts that wait although no requirement lacks a test, such as new tests for a changed
    rule. No step leads to them, so Now has to."""
    if project not in DRAFTING:
        return []
    scope = in_scope(conn, release, project)
    return [d for d in reviews.waiting(conn, project) if d.kind == "test" and d.state.requirement in scope]


def going_runs(begin, project: str) -> dict[tuple[str, str], dict]:
    with begin() as tx:                    # it may find that a run died, and says so in its row
        return {(r["kind"], r["ac"]): r for r in runs_going(tx, project)}


def records_of(project: str, path: str, ac: str) -> str:
    """The same thing in Records, whose draft pages read the reference project only. For another
    project, the criterion's page."""
    return path if project == PROJECT else in_project(f"/items/{ac}", project)


# --- Decide -----------------------------------------------------------------------

NAMES_SOMETHING = re.compile(r"\b(?:CR|REQ|AC)-\d+")


def questions(asked: list[str]) -> tuple[list[str], list[str]]:
    """AI's open questions in two groups: those that name a change, a requirement or a criterion ask
    whether this is the right thing to check at all, so they come first. The rest are details."""
    first = [q for q in asked if NAMES_SOMETHING.search(q)][:3]
    return first or asked[:2], [q for q in asked if q not in (first or asked[:2])]


@router.get(PREFIX + "/decide/{ref}", response_class=HTMLResponse)
def decide(request: Request, release: str, ref: str, editing: bool = False, recorded: int | None = None,
           project: str = Depends(drafting_project), conn: Connection = Depends(db)):
    return decide_page(request, conn, release, ref, editing=editing, recorded=recorded)


@router.post(PREFIX + "/decide/{ref}", response_class=HTMLResponse)
def record_decision(request: Request, release: str, ref: str, form: dict = Depends(read_form),
                    project: str = Depends(drafting_project), conn: Connection = Depends(db), begin=Depends(writer)):
    """Approve or reject, then back to the rule's story, which has the next thing."""
    scope, about = in_scope(conn, release, project), reviews.load_draft(conn, ref, project).state.requirement
    return save(request, conn, begin, release, ref, form, reviews.choose,
                story_address(project, release, about if about in scope else ""))


@router.post(PREFIX + "/decide/{ref}/edit", response_class=HTMLResponse)
def record_edit(request: Request, release: str, ref: str, form: dict = Depends(read_form),
                project: str = Depends(drafting_project), conn: Connection = Depends(db), begin=Depends(writer)):
    """Save new text. The free checks run again, and it still needs a decision."""
    return save(request, conn, begin, release, ref, form, reviews.change, address(project, release, f"/decide/{ref}"))


def save(request: Request, conn: Connection, begin, release: str, ref: str, form: dict, act, then: str) -> HTMLResponse:
    project = request.state.project.key
    release_or_404(conn, release, project)
    reviews.load_draft(conn, ref, project)          # an unknown draft is a 404, not a refusal
    try:
        response = RedirectResponse(f"{then}?recorded={reviews.save_decision(ref, form, begin, act, project)}", status_code=303)
    except ReviewError as e:
        response = decide_page(request, conn, release, ref, refused=reviews.why_refused(e), form=form,
                               editing=act is reviews.change)
    remember_reviewer(response, reviewer_in(form))
    return response


def decide_page(request: Request, conn: Connection, release: str, ref: str, *, editing: bool = False,
                recorded: int | None = None, refused: str = "", form: dict | None = None) -> HTMLResponse:
    project = request.state.project.key
    d, form = reviews.load_draft(conn, ref, project), form or {}
    s = d.state
    waiting = reviews.waiting(conn, project)
    beside = [x for x in waiting if x.kind == d.kind and x.state.requirement == s.requirement]
    refs = [x.ref for x in beside]
    result = release_or_404(conn, release, project)
    d.standing = next((x.standing for x in waiting if x.ref == ref), {})
    first, rest = questions(s.open_questions)
    approval = next((x for x in decisions(conn, project=project)
                     if x["action"] == "APPROVE" and x["external_id"] == s.source_ac), None)
    return show(request, "decide", conn, release, records=records_of(project, f"/review/{ref}", s.source_ac), **reviews.facts(conn, d),
                refs=refs, replaced=s.status == "DRAFT" and ref not in refs,
                next_ref=refs[(refs.index(ref) + 1) % len(refs)] if ref in refs and len(refs) > 1 else None,
                result=result, unblocks=d.kind == "test" and any(
                    r["rule"].startswith("UNCOVERED") and r["impact"] == "BLOCKED" and r["requirement"] == s.requirement
                    for r in result.reasons),
                first=first, rest=rest, approval=approval, source_by_ai=approval is not None,
                back=story_address(project, release, s.requirement if s.requirement in in_scope(conn, release, project) else ""), form=form, refused=refused,
                editing=editing and s.status == "DRAFT" and d.verdict != "reject",
                done=reviews.just_recorded(conn, recorded), new_cost=drafting.KINDS[d.kind].cost,
                reviewer=form.get("reviewer") or remembered_reviewer(request), status=409 if refused else 200)


# --- Paid drafting: see it, pay with one click, watch the real steps ---------------

@router.get(PREFIX + "/draft/{kind}/{ac}", response_class=HTMLResponse)
def preview(request: Request, release: str, ac: str, kind: drafting.Kind = Depends(drafting.kind_of),
            project: str = Depends(drafting_project), conn: Connection = Depends(db), begin=Depends(writer)):
    """Free: what AI would read, what it costs and what it would replace."""
    return preview_page(request, conn, begin, release, kind, ac)


def preview_page(request: Request, conn: Connection, begin, release: str, kind: drafting.Kind, ac: str,
                 refused: str = "") -> HTMLResponse:
    project = request.state.project.key
    run = going_runs(begin, project).get((kind.key, ac))
    return show(request, "draft", conn, release, records=records_of(project, f"/draft/{kind.key}/{ac}", ac), kind=kind, run=run,
                job=drafting.prepare(conn, kind, ac, project=project), refused=refused, status=409 if refused else 200)


@router.post(PREFIX + "/draft/{kind}/{ac}", response_class=HTMLResponse)
def pay_for_drafts(request: Request, release: str, ac: str, kind: drafting.Kind = Depends(drafting.kind_of),
                   form: dict = Depends(read_form), project: str = Depends(drafting_project),
                   conn: Connection = Depends(db), begin=Depends(writer)):
    """Paid: one click, one run. A second click finds the run that is already going."""
    release_or_404(conn, release, project)
    try:
        started = start(engine(), kind.key, ac, seen=form.get("seen"), started_by=remembered_reviewer(request),
                        project=project)
    except KeyError as e:
        raise HTTPException(404, f"unknown acceptance criterion {ac}") from e
    except Refused as e:
        return preview_page(request, conn, begin, release, kind, ac, refused=str(e))
    return RedirectResponse(address(project, release, f"/runs/{started.run_id}"), status_code=303)


def run_in(conn: Connection, run_id: int, project: str) -> dict:
    """The run, if it is this project's: its IDs mean something else in another one."""
    run = drafting.run_or_404(conn, run_id)
    if run["project"] != project:
        raise HTTPException(404, f"unknown drafting run {run_id}")
    return run


def run_context(conn: Connection, run: dict, at: str) -> dict:
    """The run's facts, with the way on: to its first draft, or to a new free preview."""
    own = CANDIDATES[run["kind"]]
    ids = set(conn.execute(select(own.id).where(own.grounded_output_id == run["output_id"])).scalars())
    made = [d.ref for d in reviews.waiting(conn, run["project"]) if d.kind == run["kind"] and d.state.id in ids] if ids else []
    on = f"{at}/decide/{made[0]}" if made else at if run["drafts"] else f"{at}/draft/{run['kind']}/{run['ac']}"
    return {**drafting.run_context(run), "at": at, "left": len(made), "on": "" if run["going"] else on}


@router.get(PREFIX + "/runs/{run_id}", response_class=HTMLResponse)
def run_page(request: Request, release: str, run_id: int, project: str = Depends(drafting_project), begin=Depends(writer)):
    with begin() as conn:
        run = run_in(conn, run_id, project)
        context = run_context(conn, run, address(project, release))
        context.pop("at")
        return show(request, "run", conn, release, records=records_of(project, f"/draft/runs/{run_id}", run["ac"]), steps=STEPS,
                    words=items.titles(conn, [run["ac"]], project).get(run["ac"], ""), **context)


@router.get(PREFIX + "/runs/{run_id}/live", response_class=HTMLResponse)
def run_live(request: Request, release: str, run_id: int, project: str = Depends(drafting_project),
             begin=Depends(writer)):
    """The part of the run page that changes, for draft_run.js to ask for every second."""
    with begin() as conn:
        release_or_404(conn, release, project)
        context = run_context(conn, run_in(conn, run_id, project), address(project, release))
    return templates.TemplateResponse(request, "guided/run_live.html", context, headers={"Cache-Control": "no-store"})


@router.post(PREFIX + "/runs/{run_id}/stop")
def stop_run(request: Request, release: str, run_id: int, project: str = Depends(drafting_project),
             begin=Depends(writer)):
    """Free: the run ends before its next paid step. The run's page shows when it has."""
    with begin() as conn:
        release_or_404(conn, release, project)
        run_in(conn, run_id, project)
        ask_to_stop(conn, run_id, remembered_reviewer(request))
    return RedirectResponse(address(project, release, f"/runs/{run_id}"), status_code=303)


# --- The plan ------------------------------------------------------------------------

@router.get(PREFIX + "/plan", response_class=HTMLResponse)
def plan(request: Request, release: str, project: str = Depends(known_project), conn: Connection = Depends(db),
         begin=Depends(writer)):
    """Free: every step that is left, who takes it and its price. Fixed rules write it from the open
    reasons, and each paid step has its own click."""
    result = release_or_404(conn, release, project)
    going = going_runs(begin, project) if project in DRAFTING else {}
    work = find_work(conn, result, project)
    todo = work.blocking or work.mine
    groups = [{"step": s, "path": path_of(s), "run": going.get((s.writes, s.ac)),
               "seen": latest_run(conn, s.writes, s.ac, project) if s.writes else 0} for s in todo]
    cleared = [d for d in decisions(conn, project=project) if d["action"] == "APPROVE" and d["test_candidate_id"]
               and d["requirement"] in in_scope(conn, release, project)]
    return show(request, "plan", conn, release, result=result, records=in_project(f"/releases/{release}", project),
                work=work, groups=groups, later=[s for s in work.mine if s not in todo], cleared=cleared, cost=sum(p.cost for g in groups for p in g["path"]),
                yours=sum(p.who == YOU for g in groups for p in g["path"]), drafting=project in DRAFTING)


# --- Accepting a risk --------------------------------------------------------------

@router.get(PREFIX + "/risk/{rule}/{item:path}", response_class=HTMLResponse)
def risk(request: Request, release: str, rule: str, item: str, project: str = Depends(known_project),
         conn: Connection = Depends(db)):
    return risk_page(request, conn, release, rule, item)


def risk_page(request: Request, conn: Connection, release: str, rule: str, item: str, refused: str = "",
              form: dict | None = None) -> HTMLResponse:
    """One reason that a person may accept, or an acceptance that may be withdrawn."""
    project, form = request.state.project.key, form or {}
    result = release_or_404(conn, release, project)
    reason = next((r for r in result.reasons if (r["rule"], r["item"]) == (rule, item)), None)
    if reason is None:
        raise HTTPException(404, f"The rules give no such reason for {item} in {release}. It may be resolved.")
    row = reasons.reason_rows(conn, release, [reason], project)[rule][0]
    blocked = sum(r["impact"] == "BLOCKED" for r in result.reasons)
    record = items.record(conn, item, project)
    return show(request, "risk", conn, release, result=result, records=in_project(f"/items/{item}", project),
                reason=reason, row=row, rec=record, allowed=can_accept(reason), acceptance=reason.get("acceptance"),
                title=items.titles(conn, [reason["requirement"], item], project), others=blocked - 1,
                refused=refused, form=form, reviewer=form.get("reviewer") or remembered_reviewer(request),
                status=409 if refused else 200)


@router.post(PREFIX + "/risk/{rule}/{item:path}", response_class=HTMLResponse)
def accept_risk(request: Request, release: str, rule: str, item: str, form: dict = Depends(read_form),
                project: str = Depends(known_project), conn: Connection = Depends(db), begin=Depends(writer)):
    """The same function as `uv run accept-risk`, which refuses an S1, a missing name and a missing reason."""
    release_or_404(conn, release, project)
    action = "REVOKE" if form.get("action") == "withdraw" else "ACCEPT"
    try:
        with begin() as tx:
            # Two clicks at once: the second waits here, then finds the risk already accepted.
            tx.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                       {"key": f"risk {project} {release} {rule} {item}"})
            risk_acceptance.record(tx, release, rule, item, accepted_by=reviewer_in(form),
                                   reason=form.get("note", ""), action=action, project=project)
        response = RedirectResponse(address(project, release) + (f"?accepted={quote(item)}" if action == "ACCEPT" else ""),
                                    status_code=303)
    except AcceptanceError as e:
        response = risk_page(request, conn, release, rule, item, refused=str(e), form=form)
    remember_reviewer(response, reviewer_in(form))
    return response


def in_scope(conn: Connection, release: str, project: str) -> set[str]:
    return set(conn.execute(text("""
        SELECT r.external_id FROM release_scope rs JOIN requirement r ON r.id = rs.requirement_id
        JOIN release rel ON rel.id = rs.release_id JOIN project p ON p.id = rel.project_id
        WHERE p.key = :project AND rel.external_id = :release AND rs.in_scope"""),
        {"project": project, "release": release}).scalars())


# --- What was decided --------------------------------------------------------------

@router.get(PREFIX + "/decisions", response_class=HTMLResponse)
def past(request: Request, release: str, project: str = Depends(known_project), conn: Connection = Depends(db)):
    """Decisions about this release's requirements, and the risks accepted for it, newest first."""
    ensure_review_tables(conn)
    release_or_404(conn, release, project)
    scope = in_scope(conn, release, project)
    made = [{"at": d["decided_at"], "decision": d, "risk": None} for d in decisions(conn, project=project)
            if d["requirement"] in scope]
    made += [{"at": a["recorded_at"], "decision": None, "risk": a}
             for a in risk_acceptance.history(conn, release, project)]
    return show(request, "decisions", conn, release, records="/review/history",
                made=sorted(made, key=lambda m: m["at"], reverse=True))
