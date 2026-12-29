"""One rule's story on one page (W8-27, ADR 0015): is the release safe to ship, the rule, what is out of
date, what AI drafted, and how the tests went. The app's front door.

Display only, except for two forms, which go through test_log.record. The decision is the readiness
rules' own. Everything on the page is a record, AI's text or a rule's result, and the template says which.
"""

import re
from collections import Counter
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from delivery_assurance import test_log
from delivery_assurance.readiness import IMPACT_ORDER, Readiness, assess
from delivery_assurance.test_log import TestLogError
from delivery_assurance.traceability import run_sql
from delivery_assurance.web import drafting, reviews
from delivery_assurance.web.core import (DRAFTING, chosen_release, db, in_project, known_project, last_project, page,
                                         projects, read_form, release_or_404, remember_reviewer, remembered_reviewer,
                                         reviewer_in, writer)
from delivery_assurance.web.guided.shell import DECISION, STORY, show, story_address

router = APIRouter()

FIRST = "DEMO"       # what a new visitor sees: the project written to be followed from start to finish
NEEDS_A_PERSON = ("BLOCKED", "REVIEW_REQUIRED")
WORDS = {            # one line for each rule that found something, singular and plural
    "OPEN_S1_DEFECT": ("critical defect is open", "critical defects are open"),
    "OPEN_S2_DEFECT": ("serious defect is open", "serious defects are open"),
    "UNCOVERED_P0": ("rule has no active test", "rules have no active test"),
    "UNCOVERED_RELEASE_BLOCKING": ("rule has no active test", "rules have no active test"),
    "UNCOVERED_P1": ("rule has no active test", "rules have no active test"),
    "CRITERION_NOT_TESTED": ("approved criterion has no test", "approved criteria have no test"),
    "LATEST_RUN_FAIL": ("test failed its last run", "tests failed their last run"),
    "LATEST_RUN_BLOCKED": ("test couldn’t finish its last run", "tests couldn’t finish their last run"),
    "LATEST_RUN_NOT_RUN": ("test hasn’t been run", "tests haven’t been run"),
    "STALE_TEST": ("test passed, but before the rule changed", "tests passed, but before the rule changed"),
    "NO_SCOPE": ("release has nothing in scope", "releases have nothing in scope")}


# --- Which story ----------------------------------------------------------------------

@router.get("/", include_in_schema=False)
@router.get("/story", include_in_schema=False)
def front_door(request: Request, conn: Connection = Depends(db)):
    """The release opened last, or the demo's."""
    loaded = projects(conn)
    project = last_project(request, conn) if request.cookies.get("project") in loaded else FIRST if FIRST in loaded else None
    if project is None:
        return RedirectResponse(in_project("/releases", last_project(request, conn)))
    known = [r["release"] for r in run_sql(conn, "releases", project=project)]
    if not known:
        return RedirectResponse(in_project("/releases", project))
    last = chosen_release(request, project)
    return RedirectResponse(story_address(project, last if last in known else known[-1]))


@router.get("/story/p/{project}", response_class=HTMLResponse)
def pick(request: Request, project: str = Depends(known_project), conn: Connection = Depends(db)):
    """Every release with the rules' decision, and the other projects."""
    found = [(r["release"], assess(conn, r["release"], project)) for r in run_sql(conn, "releases", project=project)]
    return page(request, "guided/pick.html", conn, records=in_project("/releases", project), at="", story="",
                start="/story/p", releases=[(name, DECISION[r.decision], sum(x["impact"] == "BLOCKED" for x in r.reasons))
                                            for name, r in found],
                others=[p for key, p in projects(conn).items() if key != project])


# --- The story ------------------------------------------------------------------------

@router.get(STORY, response_class=HTMLResponse)
def release_story(request: Request, release: str, recorded: int | None = None, project: str = Depends(known_project),
                  conn: Connection = Depends(db)):
    """The release, with the rule that needs a person most."""
    return story_page(request, conn, release, recorded=recorded)


@router.get(STORY + "/{requirement}", response_class=HTMLResponse)
def requirement_story(request: Request, release: str, requirement: str, recorded: int | None = None, logged: int | None = None,
                      project: str = Depends(known_project), conn: Connection = Depends(db)):
    return story_page(request, conn, release, requirement, recorded=recorded, logged=logged)


@router.post(STORY + "/{requirement}/tests/{test}", response_class=HTMLResponse)
def record(request: Request, release: str, requirement: str, test: str, form: dict = Depends(read_form),
           project: str = Depends(known_project), conn: Connection = Depends(db), begin=Depends(writer)):
    """Record a result, retire a test or keep it. One transaction: the entry and what it changes."""
    release_or_404(conn, release, project)
    try:
        ran_on, seen = form.get("ran_on", "").strip(), form.get("seen", "")
        try:
            day = date.fromisoformat(ran_on) if ran_on else None
        except ValueError as e:
            raise TestLogError("write the day as year-month-day, such as 2026-12-29") from e
        with begin() as tx:
            entry = test_log.record(tx, project, release, test, form.get("action", ""), person=reviewer_in(form),
                                    note=form.get("note", ""), outcome=form.get("outcome"), build=form.get("build"),
                                    ran_on=day, seen=int(seen) if seen.isdigit() else -1)
        response = RedirectResponse(f"{story_address(project, release, requirement)}?logged={entry}", status_code=303)
    except TestLogError as e:
        response = story_page(request, conn, release, requirement, refused=str(e), form={**form, "test": test})
    remember_reviewer(response, reviewer_in(form))
    return response


def story_page(request: Request, conn: Connection, release: str, requirement: str = "", *, recorded: int | None = None,
               logged: int | None = None, refused: str = "", form: dict | None = None) -> HTMLResponse:
    project = request.state.project.key
    result = release_or_404(conn, release, project)
    rules = in_release(conn, release, result, project)
    if requirement and requirement not in {r["id"] for r in rules}:
        raise HTTPException(404, f"{requirement} isn't in the scope of {release}")
    chosen = requirement or (rules[0]["id"] if rules else "")
    told = tell(conn, release, result, chosen, project) if chosen else {"rule": None}
    entry = next((e for e in test_log.history(conn, project) if e["id"] == logged), None) if logged else None
    return show(request, "story", conn, release, result=result, refused=refused, form=form or {},
                records=in_project(f"/items/{chosen}" if chosen else f"/releases/{release}", project),
                rules=rules, others=[r for r in rules if r["id"] != chosen],
                elsewhere=sum(r["open"] for r in rules if r["id"] != chosen), found=found(result, chosen),
                done=reviews.just_recorded(conn, recorded), entry=entry, today=date.today().isoformat(),
                drafting=project in DRAFTING, can_record=project in test_log.PROJECTS, cost=drafting.KINDS["test"].cost,
                reviewer=(form or {}).get("reviewer") or remembered_reviewer(request),
                status=409 if refused else 200, **told)


def found(result: Readiness, requirement: str) -> list[str]:
    """What the rules found about this requirement (or the release itself), worst first, in words."""
    counts = Counter(r["rule"] for r in result.reasons
                     if r["impact"] in NEEDS_A_PERSON and r["requirement"] in (requirement or None, None))
    return [f"{n} {WORDS.get(rule, (rule, rule))[n != 1]}" for rule, n in counts.items()]


def in_release(conn: Connection, release: str, result: Readiness, project: str) -> list[dict]:
    """The requirements in scope, the one that needs a person most first. With nothing open, a
    requirement whose rule changed comes first."""
    open_ = {}
    for r in result.reasons:
        if r["impact"] in NEEDS_A_PERSON and r["requirement"]:
            open_.setdefault(r["requirement"], []).append(IMPACT_ORDER.index(r["impact"]))
    rows = conn.execute(text("""
        SELECT r.external_id AS id, r.title, r.priority,
               EXISTS (SELECT 1 FROM requirement_change c WHERE c.requirement_id = r.id) AS changed
        FROM release_scope rs JOIN requirement r ON r.id = rs.requirement_id
        JOIN release rel ON rel.id = rs.release_id JOIN project p ON p.id = rel.project_id
        WHERE p.key = :project AND rel.external_id = :release AND rs.in_scope"""),
        {"project": project, "release": release}).mappings()
    rules = [{**r, "open": len(open_.get(r["id"], [])), "blocks": 0 in open_.get(r["id"], [])} for r in rows]
    return sorted(rules, key=lambda r: (min(open_.get(r["id"], [9])), not r["changed"], r["priority"], r["id"]))


def tell(conn: Connection, release: str, result: Readiness, requirement: str, project: str) -> dict:
    """Everything the page says about one requirement, read from the records."""
    ids = {"project": project, "release": release, "requirement": requirement}

    def rows(sql: str) -> list[dict]:
        return [dict(r) for r in conn.execute(text(sql), ids).mappings()]

    rule = rows("""
        SELECT r.external_id AS id, r.title, r.description, r.version, r.effective_date, r.owner FROM requirement r
        JOIN project p ON p.id = r.project_id AND p.key = :project WHERE r.external_id = :requirement""")[0]
    change = next(iter(rows("""
        SELECT c.external_id AS id, c.change_description AS description, c.requested_date AS requested
        FROM requirement_change c JOIN requirement r ON r.id = c.requirement_id
        JOIN project p ON p.id = r.project_id AND p.key = :project
        WHERE r.external_id = :requirement AND c.status IN ('APPROVED', 'IMPLEMENTING')
        ORDER BY c.requested_date DESC NULLS LAST, c.external_id DESC LIMIT 1""")), None)
    criteria = rows("""
        SELECT a.external_id AS id, a.criterion, a.status, a.origin, a.approved_by FROM acceptance_criterion a
        JOIN requirement r ON r.id = a.requirement_id JOIN project p ON p.id = r.project_id AND p.key = :project
        WHERE r.external_id = :requirement ORDER BY 1""")
    tests = rows("""
        SELECT t.external_id AS id, t.title, t.status, t.origin, t.approved_by, t.steps, t.expected_result,
               array_remove(array_agg(DISTINCT a.external_id), NULL) AS criteria,
               run.id AS run, run.outcome, run.build_id AS build, run.executed_at, run.recorded_by, run.evidence_uri AS evidence
        FROM trace_link l JOIN requirement r ON r.id = l.requirement_id AND r.external_id = :requirement
        JOIN project p ON p.id = r.project_id AND p.key = :project
        JOIN test_case t ON t.id = l.test_case_id
        LEFT JOIN acceptance_criterion a ON a.id = l.acceptance_criterion_id
        LEFT JOIN LATERAL (   -- the run the readiness rule reads: latest_runs.sql
            SELECT e.external_id AS id, e.outcome, e.build_id, e.executed_at, e.recorded_by, e.evidence_uri
            FROM test_execution e JOIN release rel ON rel.id = e.release_id AND rel.external_id = :release
            WHERE e.test_case_id = t.id ORDER BY e.executed_at DESC NULLS LAST, e.external_id DESC LIMIT 1) run ON true
        WHERE l.status = 'ACTIVE'
        GROUP BY t.id, run.id, run.outcome, run.build_id, run.executed_at, run.recorded_by, run.evidence_uri ORDER BY 1""")

    stale = {r["item"] for r in result.reasons if r["rule"] == "STALE_TEST" and r["requirement"] == requirement}
    chosen, last = {}, {}
    for e in test_log.history(conn, project):
        last[e["test"]] = e["id"]
        if e["action"] in ("RETIRE", "KEEP"):
            chosen[e["test"]] = e
    for t in tests:
        t.update(stale=t["id"] in stale, choice=chosen.get(t["id"]), seen=last.get(t["id"], 0),
                 steps=step_list(t["steps"]))
        t["proven"] = t["outcome"] == "PASS" and not t["stale"]
    active = [t for t in tests if t["status"] == "ACTIVE"]
    old = [t for t in active if t["stale"] and not t["choice"]]        # nobody has decided about it yet
    used = [t for t in active if t not in old]
    covered = {ac for t in used for ac in t["criteria"]}

    waiting = {"test": {}, "ac": {}}
    for d in reviews.waiting(conn, project) if project in DRAFTING else ():
        if d.state.requirement == requirement:
            waiting[d.kind].setdefault(d.state.source_ac, []).append(d)
    approved = [{**a, "drafts": waiting["test"].pop(a["id"], []), "tested": a["id"] in covered}
                for a in criteria if a["status"] == "APPROVED"]
    told = {"rule": rule, "change": change, "before": [a for a in criteria if a["status"] == "SUPERSEDED"],
            "criteria": approved, "unclear": [{**a, "drafts": waiting["ac"].get(a["id"], [])} for a in criteria
                                              if a["status"] == "DRAFT"] if not approved else [],
            "old": old, "used": used, "retired": [t for t in tests if t["status"] == "RETIRED"],
            "unused": [t for t in tests if t["status"] == "NEEDS_REVIEW"],
            "defects": rows("""
                SELECT DISTINCT d.external_id AS id, d.summary, d.severity, d.owner_team AS owner FROM defect d
                JOIN requirement r ON r.id = d.requirement_id JOIN project p ON p.id = r.project_id AND p.key = :project
                WHERE r.external_id = :requirement AND d.status IN ('OPEN', 'IN_PROGRESS') AND d.severity IN ('S1', 'S2')
                ORDER BY 1""")}
    told["next"] = next_step(told, result, requirement)
    return told


def step_list(steps: str | None) -> list[str]:
    """Stored steps ("1. Log in; 2. Pay") as sentences, numbered only when there is more than one."""
    found = [f"{s.strip().rstrip('.')}." for s in re.split(r";\s+(?=\d+\. )|\n", steps or "") if s.strip()]
    return found if len(found) > 1 else [re.sub(r"^1\. ", "", s) for s in found]


def next_step(told: dict, result: Readiness, requirement: str) -> tuple[str, str] | None:
    """The first thing on the page that still needs a person, from top to bottom."""
    def some(n: int, one: str, many: str) -> str:
        return one if n == 1 else many.format(n)

    rules = {r["rule"] for r in result.reasons if r["requirement"] == requirement and r["impact"] in NEEDS_A_PERSON}
    no_test = any(r == "CRITERION_NOT_TESTED" or r.startswith("UNCOVERED") for r in rules)
    drafts = sum(len(a["drafts"]) for a in told["criteria"])
    unproven = [t for t in told["used"] if not t["proven"]]
    if told["old"]:
        return some(len(told["old"]), "Decide what happens to the test that is out of date",
                    "Decide what happens to the {} tests that are out of date"), "#old"
    if drafts and no_test:
        return some(drafts, "Check the test that AI drafted", "Check the {} tests that AI drafted"), "#new"
    if no_test:
        return "Get a test for what isn’t tested yet", "#new"
    if unproven and rules:
        return some(len(unproven), "Run the test and record how it went", "Run {} tests and record how they went"), "#results"
    if told["defects"] and rules:
        return "The open defects have to be fixed first", "#defects"
    return None
