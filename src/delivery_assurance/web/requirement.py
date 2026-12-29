"""A requirement on one page (W8-29): the rule, its criteria, its tests and its open defects, read for one release.

Display only, except for the forms on a test, which go through test_log.record.
"""

import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from delivery_assurance import agent_runs, test_log
from delivery_assurance.readiness import IMPACT_ORDER, Readiness
from delivery_assurance.test_log import TestLogError
from delivery_assurance.traceability import requirement_evidence
from delivery_assurance.web import items, reasons, reviews
from delivery_assurance.web.core import (DRAFTING, chosen_release, db, href_for, known_project, page, read_form,
                                         release_or_404, remember_reviewer, remembered_reviewer, reviewer_in, writer)
from delivery_assurance.web.rules import query_of, reasons_naming

router = APIRouter()


@router.post("/p/{project}/items/{requirement}/tests/{test}", response_class=HTMLResponse)
def record(request: Request, requirement: str, test: str, form: dict = Depends(read_form),
           project: str = Depends(known_project), conn: Connection = Depends(db), begin=Depends(writer)):
    """Record a result, retire a test or keep it. One transaction: the entry and what it changes."""
    release = form.get("release", "")
    release_or_404(conn, release, project)
    rec = items.record(conn, requirement, project)
    if rec is None or rec["kind"] != "REQ":
        raise HTTPException(404, f"unknown requirement {requirement}")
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
        response = RedirectResponse(f"{href_for(requirement, project)}?release={release}&logged={entry}#tests", 303)
    except TestLogError as e:
        response = requirement_page(request, conn, requirement, rec, refused=str(e), form={**form, "test": test})
    remember_reviewer(response, reviewer_in(form))
    return response


def requirement_page(request: Request, conn: Connection, requirement: str, rec: dict, *, refused: str = "",
                     form: dict | None = None) -> HTMLResponse:
    project, form = request.state.project.key, form or {}
    named = reasons_naming(conn, requirement, project)
    releases = in_releases(conn, requirement, project)
    release = pick(form.get("release") or request.query_params.get("release", ""), chosen_release(request, project),
                   named, releases)
    result = release_or_404(conn, release, project) if release else None
    mine = sorted((r for r in named if r["release"] == release), key=lambda r: IMPACT_ORDER.index(r["impact"]))
    rows = [row for group in reasons.reason_rows(conn, release, mine, project).values() for row in group]
    here = href_for(requirement, project)
    for row in rows:
        if row.rule == "UNCLEAR_CRITERIA":   # the release page lists the IDs; here is why
            row.more = next(r["detail"] for r in mine if r["rule"] == row.rule).partition(". ")[2]
        if row.href == here:            # its next step would lead back to this page
            row.action, row.step = row.item, row.step or "Get a test written for it"
    logged = request.query_params.get("logged", "")
    response = page(
        request, "requirement.html", conn, item=requirement, rec=rec, about=release, reasons=named,
        releases=releases, rows=rows, worst=mine[0]["impact"] if mine else "",
        query=query_of(mine[0]["rule"]) if mine else None, rule=mine[0]["rule"] if mine else "",
        elsewhere=sorted({(r["release"], r["impact"]) for r in named if r["release"] != release
                          and r["impact"] in ("BLOCKED", "REVIEW_REQUIRED")}),
        story=items.story(conn, requirement, project), can_record=bool(release) and project in test_log.PROJECTS,
        agent=bool(agent_runs.can_start(conn, requirement, project=project).eligible_tests),
        entry=next((e for e in test_log.history(conn, project) if str(e["id"]) == logged), None),
        refused=refused, form=form, today=date.today().isoformat(),
        reviewer=form.get("reviewer") or remembered_reviewer(request),
        **tell(conn, release, result, requirement, project))
    if refused:
        response.status_code = 409
    return response


def in_releases(conn: Connection, requirement: str, project: str) -> list[str]:
    """The releases it is in the scope of, newest first."""
    return list(conn.execute(text("""
        SELECT rel.external_id FROM release_scope rs JOIN requirement r ON r.id = rs.requirement_id
        JOIN release rel ON rel.id = rs.release_id JOIN project p ON p.id = rel.project_id AND p.key = :project
        WHERE r.external_id = :requirement AND rs.in_scope ORDER BY rel.external_id DESC"""),
        {"project": project, "requirement": requirement}).scalars())


def pick(asked: str, last: str, named: list[dict], releases: list[str]) -> str:
    """The release the page is about: the one in the address, the one opened last, the one it holds back
    most, or the newest. "" when it is in none."""
    worst = min(named, key=lambda r: IMPACT_ORDER.index(r["impact"]))["release"] if named else ""
    return next((r for r in (asked, last, worst, *releases) if r in releases), "")


def tell(conn: Connection, release: str, result: Readiness | None, requirement: str, project: str) -> dict:
    """Its change, criteria, tests and defects, read from the records."""
    ids = {"project": project, "release": release, "requirement": requirement}

    def rows(sql: str) -> list[dict]:
        return [dict(r) for r in conn.execute(text(sql), ids).mappings()]

    change = next(iter(rows("""
        SELECT c.external_id AS id, c.change_description AS description, c.requested_date AS requested
        FROM requirement_change c JOIN requirement r ON r.id = c.requirement_id
        JOIN project p ON p.id = r.project_id AND p.key = :project
        WHERE r.external_id = :requirement AND c.status IN ('APPROVED', 'IMPLEMENTING')
        ORDER BY c.requested_date DESC NULLS LAST, c.external_id DESC LIMIT 1""")), None)
    criteria = rows("""
        SELECT a.external_id AS id, a.criterion, a.status FROM acceptance_criterion a
        JOIN requirement r ON r.id = a.requirement_id JOIN project p ON p.id = r.project_id AND p.key = :project
        WHERE r.external_id = :requirement ORDER BY 1""")
    tests = rows("""
        SELECT t.external_id AS id, t.title, t.status, t.steps, t.expected_result, bool_or(l.status = 'ACTIVE') AS linked,
               array_remove(array_agg(DISTINCT a.external_id) FILTER (WHERE l.status = 'ACTIVE'), NULL) AS criteria,
               run.id AS run, run.outcome, run.build_id AS build, run.environment, run.executed_at, run.recorded_by,
               run.evidence_uri AS evidence
        FROM trace_link l JOIN requirement r ON r.id = l.requirement_id AND r.external_id = :requirement
        JOIN project p ON p.id = r.project_id AND p.key = :project
        JOIN test_case t ON t.id = l.test_case_id
        LEFT JOIN acceptance_criterion a ON a.id = l.acceptance_criterion_id
        LEFT JOIN LATERAL (   -- the run the readiness rule reads: latest_runs.sql
            SELECT e.external_id AS id, e.outcome, e.build_id, e.environment, e.executed_at, e.recorded_by, e.evidence_uri
            FROM test_execution e JOIN release rel ON rel.id = e.release_id AND rel.external_id = :release
            WHERE e.test_case_id = t.id ORDER BY e.executed_at DESC NULLS LAST, e.external_id DESC LIMIT 1) run ON true
        GROUP BY t.id, run.id, run.outcome, run.build_id, run.environment, run.executed_at, run.recorded_by,
                 run.evidence_uri ORDER BY 1""")

    stale = {r["item"] for r in result.reasons if r["rule"] == "STALE_TEST"} if result else set()
    any_release = {r["test"]: r for r in requirement_evidence(conn, requirement, project)}
    chosen, last = {}, {}
    for e in test_log.history(conn, project):
        last[e["test"]] = e["id"]
        if e["action"] in ("RETIRE", "KEEP"):
            chosen[e["test"]] = e
    for t in tests:
        t.update(stale=t["id"] in stale, choice=chosen.get(t["id"]), seen=last.get(t["id"], 0),
                 steps=step_list(t["steps"]), active=t["status"] == "ACTIVE" and t["linked"],
                 other=any_release.get(t["id"]) if not t["run"] else None)
        t["criteria"] = t["criteria"] or []

    waiting: dict[str, dict[str, list]] = {"test": {}, "ac": {}}
    for d in reviews.waiting(conn, project) if project in DRAFTING else ():
        if d.state.requirement == requirement:
            waiting[d.kind].setdefault(d.state.source_ac, []).append(d.ref)
    for a in criteria:
        a.update(tests=[t["id"] for t in tests if t["active"] and a["id"] in t["criteria"]],
                 drafts=waiting["test" if a["status"] == "APPROVED" else "ac"].get(a["id"], []))
    return {"change": change, "criteria": [a for a in criteria if a["status"] != "SUPERSEDED"],
            "before": [a for a in criteria if a["status"] == "SUPERSEDED"],
            "tests": sorted(tests, key=lambda t: (t["status"] == "RETIRED", not t["active"], t["id"])),
            "defects": rows("""
                SELECT DISTINCT d.external_id AS id, d.summary, d.severity, d.status, d.owner_team AS owner FROM defect d
                JOIN requirement r ON r.id = d.requirement_id JOIN project p ON p.id = r.project_id AND p.key = :project
                WHERE r.external_id = :requirement AND d.status IN ('OPEN', 'IN_PROGRESS') ORDER BY d.severity, 1""")}


def step_list(steps: str | None) -> list[str]:
    """Stored steps ("1. Log in; 2. Pay") as sentences, numbered only when there is more than one."""
    found = [f"{s.strip().rstrip('.')}." for s in re.split(r";\s+(?=\d+\. )|\n", steps or "") if s.strip()]
    return found if len(found) > 1 else [re.sub(r"^1\. ", "", s) for s in found]
