"""Draft ACs or tests from an AC's page (W8-06): a free preview, one paid run in the background, and
the run's own page, which shows its real steps (W8-16).

The same functions as `uv run gen-ac` and `uv run gen-tests`. A run only writes DRAFTs: what becomes part of
the project is still decided on the review pages.

drafting_runs.start keeps a click from paying twice: a run that is already going is returned instead
of a second one, and a page older than the AC's latest run (`seen`) is refused.
"""

from collections import Counter
from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from delivery_assurance.ac_generation import Target, build_target_pack, load_target
from delivery_assurance.drafting_runs import STEPS, Refused, ask_to_stop, latest_run, read_run, runs_going, start
from delivery_assurance.grounding import EvidencePack
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_queue import ac_rows, requirement_standing, test_rows
from delivery_assurance.test_evidence import build_test_pack, load_test_target
from delivery_assurance.web.core import (DRAFTING, PROJECT, chosen_release, db, engine, page, read_form,
                                         remembered_reviewer, templates, working_in, writer)
from delivery_assurance.web.reasons import criteria_by_requirement

router = APIRouter(prefix="/draft")


@dataclass(frozen=True)
class Kind:
    key: str          # in the address, and the review queue's Type filter
    noun: str
    table: str
    calls: str        # what a run pays for
    cost: float       # US dollars per run with the models of ADR 0007
    time: str


KINDS = {
    "ac": Kind("ac", "acceptance criteria", "ac_candidate",
               "one to write up to three drafts, one to judge them, one per draft to rate it",
               0.03, "about 30 seconds"),      # estimated: three Sonnet ratings at $0.006, the rest on Haiku
    "test": Kind("test", "tests", "test_candidate", "one to write the tests, one to judge them",
                 0.04, "20 to 30 seconds"),    # 12 Sonnet 5.6 runs, 2026-12-22
}


# What each step does, for a reader who hasn't seen one happen.
ABOUT = {
    "evidence": "The criterion, its requirement and the passages that match",
    "write": "AI writes the drafts and cites its sources",
    "check": "Fixed rules reject any number or ID that isn't in a source. No AI here",
    "judge": "A second AI call compares each draft with its sources",
    "rate": "One more AI call per draft rates whether it can be tested as written",
    "save": "Every draft is kept, with any problems found in it",
}


def kind_of(kind: str) -> Kind:
    if kind not in KINDS:
        raise HTTPException(404, f"{kind} can't be drafted")
    return KINDS[kind]


@dataclass
class Job:
    """What one run would work from. Building it is free."""
    kind: Kind
    target: Target
    pack: EvidencePack | None  # None: not allowed, see `blocked`
    focus: str | None         # tests only: what to test, in the person's words
    blocked: str | None
    seen: int                 # the AC's latest run, 0 if none
    undecided: int            # drafts of that run still waiting, which a new run replaces


def prepare(conn: Connection, kind: Kind, ac: str, focus: str = "", project: str = PROJECT) -> Job:
    ensure_review_tables(conn)
    focus = " ".join(focus.split()) or None
    pack = blocked = None
    try:
        target = load_target(conn, ac, project)
        if kind.key == "test":
            target, domain = load_test_target(conn, ac, project)
            pack = build_test_pack(conn, target, domain, focus=focus)
        else:
            pack = build_target_pack(conn, target)
    except KeyError as e:
        raise HTTPException(404, f"unknown acceptance criterion {ac}") from e
    except ValueError as e:              # the rule lives in load_test_target: APPROVED ACs only
        blocked = str(e)
    rows = test_rows if kind.key == "test" else ac_rows
    return Job(kind, target, pack, focus, blocked, latest_run(conn, kind.key, ac, project),
               len(rows(conn, ac=ac, project=project)))


def project_of(conn: Connection, ac: str) -> str:
    """The project of a criterion or requirement named in an address, among those AI may draft for. "" if none."""
    return conn.execute(text("""
        SELECT p.key FROM requirement r JOIN project p ON p.id = r.project_id
        LEFT JOIN acceptance_criterion a ON a.requirement_id = r.id
        WHERE :item IN (a.external_id, r.external_id) AND p.key = ANY(:keys)
        ORDER BY p.id LIMIT 1"""), {"item": ac, "keys": list(DRAFTING)}).scalar() or ""


@router.get("", response_class=HTMLResponse)
def hub(request: Request, release: str | None = None, q: str = "", conn: Connection = Depends(db),
        begin=Depends(writer)):
    """Starting point for drafting: approved ACs missing a test, draft ACs to rewrite, and a picker."""
    ensure_review_tables(conn)
    project = working_in(request, conn, project_of(conn, q.strip()))
    with begin() as writing:
        going = runs_going(writing, project)
    valid_releases = [r[0] for r in conn.execute(text(
        "SELECT rel.external_id FROM release rel JOIN project p ON p.id = rel.project_id "
        "WHERE p.key = :project ORDER BY rel.external_id DESC"), {"project": project})]
    if release == "all":
        active_release = ""
    elif release in valid_releases:
        active_release = release
    else:
        fallback = chosen_release(request, project)
        active_release = fallback if (release is None and fallback in valid_releases) else ""

    rel = active_release or None
    rows = conn.execute(text("""
        SELECT a.external_id AS ac, a.criterion, a.status,
               r.external_id AS requirement, r.title AS requirement_title, r.priority,
               count(DISTINCT t.id) FILTER (WHERE t.status = 'ACTIVE' AND l.status = 'ACTIVE') AS active_tests
        FROM acceptance_criterion a
        JOIN requirement r ON r.id = a.requirement_id
        JOIN project p ON p.id = r.project_id AND p.key = :project
        LEFT JOIN trace_link l ON l.acceptance_criterion_id = a.id
        LEFT JOIN test_case t ON t.id = l.test_case_id
        WHERE CAST(:release AS text) IS NULL
           OR EXISTS (
               SELECT 1 FROM release_scope rs2
               JOIN release rel2 ON rel2.id = rs2.release_id
               WHERE rs2.requirement_id = r.id AND rs2.in_scope AND rel2.external_id = :release
           )
        GROUP BY a.id, r.id
        ORDER BY r.priority, r.external_id, a.external_id
    """), {"project": project, "release": rel}).mappings().all()

    needle = q.strip().lower()
    all_acs = [row for row in rows if not needle or any(
        needle in (row[k] or "").lower() for k in ("ac", "criterion", "requirement", "requirement_title"))]
    standing = requirement_standing(conn, project)

    def job(kind: str, acs: list) -> dict:
        """Its criteria by requirement: first those that keep a release blocked, then the rest."""
        groups = [g | {"blocks": standing[g["requirement"]]["blocks"]}
                  for g in criteria_by_requirement(conn, acs, kind, project)]
        return {"total": len(acs), "cost": KINDS[kind].cost, "first": [g for g in groups if g["blocks"]],
                "rest": [g for g in groups if not g["blocks"]]}

    return page(request, "draft_hub.html", conn, active_release=active_release, q=q.strip(), all_acs=all_acs,
                going=going, kinds=KINDS,
                clarify=job("ac", [a for a in all_acs if a["status"] == "DRAFT"]),
                tests=job("test", [a for a in all_acs if a["status"] == "APPROVED" and not a["active_tests"]]))


@router.get("/go")
def go(kind: str = "test", ac: str = ""):
    """Jump from the 'Draft from any criterion' picker straight to its free preview page."""
    k = kind_of(kind)
    ac = ac.strip()
    if not ac:
        return RedirectResponse("/draft", status_code=303)
    return RedirectResponse(f"/draft/{k.key}/{ac}", status_code=303)


@router.get("/runs/{run_id}", response_class=HTMLResponse)
def run_page(request: Request, run_id: int, begin=Depends(writer)):
    """One run, going or ended. While it goes, draft_run.js keeps the page up to date."""
    with begin() as conn:
        run = run_or_404(conn, run_id)
        working_in(request, conn, run["project"])
        try:
            target = load_target(conn, run["ac"], run["project"])
        except KeyError:                 # a reload of the data dropped the criterion; the run stays
            target = None
        return page(request, "draft_run.html", conn, target=target, **run_context(conn, run))


@router.get("/runs/{run_id}/live", response_class=HTMLResponse)
def run_live(request: Request, run_id: int, begin=Depends(writer)):
    """The part of the run page that changes, for draft_run.js to ask for every second."""
    with begin() as conn:
        context = run_context(conn, run_or_404(conn, run_id))
    return templates.TemplateResponse(request, "draft_run_live.html", context,
                                      headers={"Cache-Control": "no-store"})


@router.post("/runs/{run_id}/stop")
def stop_run(request: Request, run_id: int, begin=Depends(writer)):
    """Free: the run ends before its next paid step. The run's page shows when it has."""
    with begin() as conn:
        run_or_404(conn, run_id)
        ask_to_stop(conn, run_id, remembered_reviewer(request))
    return RedirectResponse(f"/draft/runs/{run_id}", status_code=303)


def run_or_404(conn: Connection, run_id: int) -> dict:
    run = read_run(conn, run_id)
    if run is None:
        raise HTTPException(404, f"unknown drafting run {run_id}")
    return run


def run_context(conn: Connection, run: dict) -> dict:
    """The run's facts. `left`: how many of its drafts still wait for a decision."""
    rows = test_rows if run["kind"] == "test" else ac_rows
    waiting = {r["id"] for r in rows(conn, ac=run["ac"], project=run["project"])}
    made = conn.execute(text(f"SELECT id FROM {KINDS[run['kind']].table} WHERE grounded_output_id = :id"),
                        {"id": run["output_id"]}).scalars()
    return {"run": run, "kind": KINDS[run["kind"]], "about": ABOUT, "said": said(run),
            "ended": ended(run), "left": len(waiting & set(made))}


def ended(run: dict) -> str:
    """How a run without a good end stopped, and at which step."""
    if run["stopped_by"]:
        return "The run was stopped"
    step = next((s["title"] for s in run["steps"] if s["state"] == run["state"]), None)
    what = "The run failed" if run["state"] == "FAILED" else "The run was interrupted"
    return f"{what} at step “{step}”" if step else what


def said(run: dict) -> str:
    """The run's state in a sentence. A screen reader hears it each time it changes."""
    if run["state"] == "DONE":
        return "The drafts are ready."
    if not run["going"]:
        return f"{ended(run)}. {run['error']}"
    at = next((n for n, s in enumerate(run["steps"], start=1) if s["key"] == run["current_step"]), None)
    if run["stopping"]:
        return "Stopping before the next paid step."
    if at is None:                       # between two steps, or not at the first one yet
        return "Working."
    return f"Step {at} of {len(run['steps'])}: {run['steps'][at - 1]['title']}."


def show_preview(request: Request, conn: Connection, begin, kind: Kind, ac: str, focus: str,
                 refused: str | None = None) -> HTMLResponse:
    # Before the preview reads `seen`: a run that ends in between can only make this page out of date.
    project = working_in(request, conn, project_of(conn, ac))
    with begin() as writing:
        going = next((r for r in runs_going(writing, project)
                      if (r["kind"], r["ac"]) == (kind.key, ac)), None)
    return page(request, "draft.html", conn, job=prepare(conn, kind, ac, focus, project), going=going,
                steps=STEPS[kind.key], about=ABOUT, refused=refused)


@router.get("/{kind}/{ac}", response_class=HTMLResponse)
def preview(request: Request, ac: str, kind: Kind = Depends(kind_of), focus: str = "",
            conn: Connection = Depends(db), begin=Depends(writer)):
    """Free: the evidence a run would use, what it costs, and the drafts it would replace."""
    return show_preview(request, conn, begin, kind, ac, focus)


@router.post("/{kind}/{ac}", response_class=HTMLResponse)
def draft(request: Request, ac: str, kind: Kind = Depends(kind_of), form: dict = Depends(read_form),
          conn: Connection = Depends(db), begin=Depends(writer)):
    """Paid: start the run, or find the one already going, and open its page."""
    focus = form.get("focus", "")
    try:
        started = start(engine(), kind.key, ac, seen=form.get("seen"), focus=focus,
                        started_by=remembered_reviewer(request),
                        project=working_in(request, conn, project_of(conn, ac)))
    except KeyError as e:
        raise HTTPException(404, f"unknown acceptance criterion {ac}") from e
    except Refused as e:
        response = show_preview(request, conn, begin, kind, ac, focus, refused=str(e))
        response.status_code = 409
        return response
    return RedirectResponse(f"/draft/runs/{started.run_id}", status_code=303)


def run_summary(conn: Connection, output_id: int | None) -> dict | None:
    """What a finished run made and cost, for the review queue it leads to."""
    out = conn.execute(text("""
        SELECT id, answer_call_id, judge_call_id, error FROM grounded_output WHERE id = :id"""),
        {"id": output_id}).mappings().one_or_none() if output_id else None
    if out is None:
        return None
    for kind in KINDS.values():
        rated = "classifier_call_id" if kind.key == "ac" else "NULL::integer"
        rows = conn.execute(text(f"SELECT source_ac, check_status, {rated} AS call FROM {kind.table} "
                                 "WHERE grounded_output_id = :id"), {"id": output_id}).all()
        if rows:
            calls = {out["answer_call_id"], out["judge_call_id"], *(r.call for r in rows)} - {None}
            cost = conn.execute(text("SELECT sum(cost_usd) FROM llm_call WHERE id = ANY(:ids)"),
                                {"ids": list(calls)}).scalar()
            return {"ac": rows[0].source_ac, "kind": kind, "drafts": len(rows), "error": out["error"],
                    "checks": Counter(r.check_status for r in rows), "cost": cost}
    return None
