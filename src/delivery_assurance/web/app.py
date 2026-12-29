"""Reviewer view (W8-01, ADR 0008): FastAPI pages rendered from Jinja templates.

The routes decide nothing. Each one calls a function the CLI and tests already use
(readiness.assess, traceability.*) and hands the rows to a template. The look comes
from the @taproot-ds web components and tokens, served as static files from ui/.
"""

from collections import Counter
from dataclasses import dataclass
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import Connection, text
from starlette.exceptions import HTTPException as StarletteHTTPException

from delivery_assurance import agent_runs, readiness_summary, risk_acceptance
from delivery_assurance.readiness import BLOCKING_GAP_RULES, CRITERIA_RULE, IMPACT_ORDER, Readiness, assess
from delivery_assurance.review_queue import decisions
from delivery_assurance.traceability import (SQL_DIR, ac_gaps, requirement_chain, requirement_evidence,
                                             requirement_gaps, run_sql, test_hygiene,
                                             trace_upstream)
from delivery_assurance.web import (agent_pages, ask, changes, conflicts, drafting, explore, extraction, golden_pages, items, projects,
                                    quality, reasons, reviews, runs, summary_update)
from delivery_assurance.web.guided import agent as guided_agent, read as guided_read, story as guided_story, work as guided_work
from delivery_assurance.web.core import (FIRST, HERE, PROJECT, REFERENCE, SHOWN, TAPROOT, chosen_release, db,
                                         from_this_app, href_for, in_project, known_project, last_project, page,
                                         read_form, release_or_404, remember_reviewer, remembered_reviewer,
                                         reviewer_in, taproot_url, templates, writer)

app = FastAPI(title="Delivery assurance: reviewer view")
app.mount("/static/app", StaticFiles(directory=HERE / "static"), name="app_static")
# pnpm links packages through symlinks; mount the real folders so StaticFiles serves them.
for package in ("tokens", "web-components"):
    app.mount(taproot_url(package), StaticFiles(directory=(TAPROOT / package).resolve()), name=package)
app.include_router(agent_pages.router)
app.include_router(explore.router)
app.include_router(changes.router)
app.include_router(projects.router)
app.include_router(extraction.router)
app.include_router(conflicts.router)
app.include_router(drafting.router)
app.include_router(golden_pages.router)   # before reviews, whose /review/{ref} would catch it
app.include_router(reviews.router)
app.include_router(runs.router)
app.include_router(quality.router)
app.include_router(ask.router)
app.include_router(summary_update.router)
app.include_router(guided_story.router)
app.include_router(guided_work.router)
app.include_router(guided_read.router)
app.include_router(guided_agent.router)


# The app has no sign-in, so it answers only to its own address (D5). Checking the host too
# stops another site from pointing its own domain name at this machine.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.middleware("http")
async def own_pages_only(request: Request, call_next):
    if request.method not in ("GET", "HEAD") and not from_this_app(request):
        return error_page(request, StarletteHTTPException(
            403, "This request didn't come from a page of this app, so nothing was recorded."))
    return await call_next(request)


@app.exception_handler(StarletteHTTPException)
def error_page(request: Request, exc: StarletteHTTPException) -> HTMLResponse:
    """Errors as a page with a way back, instead of raw JSON. The status code is kept."""
    project = getattr(request.state, "project", REFERENCE)
    SHOWN.set((project.key, frozenset()))
    name = "guided/error.html" if request.url.path.startswith(("/guided", "/story")) else "error.html"
    return templates.TemplateResponse(request, name, {"error": exc, "site": {"project": project}},
                                      status_code=exc.status_code, headers=exc.headers)


def coverage(conn: Connection, release: str, project: str) -> list[dict]:
    """Requirements in scope and with an active test, by priority."""
    return run_sql(conn, "coverage_by_priority", release=release, project=project)


# --- Pages ----------------------------------------------------------------------

@app.get("/releases", include_in_schema=False)
@app.get("/releases/{rest:path}", include_in_schema=False)
@app.get("/items/{rest:path}", include_in_schema=False)
@app.get("/explore", include_in_schema=False)
def before_projects(request: Request):
    """Addresses from before a project was part of them (W8-09): bookmarks open the reference project."""
    path = quote({"/explore": "/traceability"}.get(request.url.path, request.scope["path"]))
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(in_project(path, PROJECT) + query)


@app.get("/", include_in_schema=False)
def front_page(request: Request, conn: Connection = Depends(db)):
    """The releases of the project opened last. A new visitor gets the demo."""
    return RedirectResponse(in_project("/releases", last_project(request, conn, FIRST)))


@app.get("/p/{project}", include_in_schema=False)
def project_home(project: str = Depends(known_project)):
    return RedirectResponse(in_project("/releases", project))


@app.get("/p/{project}/releases", response_class=HTMLResponse)
def home(request: Request, project: str = Depends(known_project), conn: Connection = Depends(db)):
    """Every release with its readiness decision and reason counts."""
    releases = []
    for row in reversed(run_sql(conn, "releases", project=project)):      # newest first
        result = assess(conn, row["release"], project)
        releases.append({
            **row, "decision": result.decision, "counts": Counter(r["impact"] for r in result.reasons),
            "covered": sum(p["covered"] for p in coverage(conn, row["release"], project))})
    return page(request, "home.html", conn, release="", releases=releases)


@dataclass(frozen=True)
class Rule:
    """How one readiness rule is shown. Display only: the SQL decides."""
    impact: str
    sql: str      # its query under sql/, without .sql; "" when the rule isn't a query
    title: str    # plain-English name for the rule
    check: str    # what must be true for it to pass


IMPACTS = IMPACT_ORDER   # worst first

RULES = {
    "NO_SCOPE": Rule("REVIEW_REQUIRED", "readiness/no_scope", "Nothing in scope",
                     "The release has at least one requirement in scope"),
    "OPEN_S1_DEFECT": Rule("BLOCKED", "readiness/open_defects", "Open S1 defect",
                           "No requirement in scope has an open S1 (critical) defect"),
    "OPEN_S2_DEFECT": Rule("BLOCKED", "readiness/open_defects", "Open S2 defect",
                           "No requirement in scope has an open S2 (high) defect without a documented risk acceptance"),
    "UNCOVERED_P0": Rule("BLOCKED", "readiness/uncovered", "Missing active test (P0)",
                         "Every P0 requirement has an active test, or a recorded risk acceptance"),
    "UNCOVERED_RELEASE_BLOCKING": Rule("BLOCKED", "readiness/uncovered", "Missing active test (release-blocking)",
                                       "Every release-blocking requirement has an active test"),
    "UNCOVERED_P1": Rule("REVIEW_REQUIRED", "readiness/uncovered", "Missing active test (P1)",
                         "Every other P1 requirement has an active test"),
    "CRITERION_NOT_TESTED": Rule("REVIEW_REQUIRED", "readiness/untested_criteria", "Criterion without a test",
                                 "Every approved criterion of a P0 or P1 requirement has an active test"),
    "LATEST_RUN_FAIL": Rule("REVIEW_REQUIRED", "readiness/latest_runs", "Latest test run failed",
                            "No P0 or P1 test failed its latest run in this release"),
    "LATEST_RUN_BLOCKED": Rule("REVIEW_REQUIRED", "readiness/latest_runs", "Latest test run blocked",
                               "No P0 or P1 test was blocked in its latest run in this release"),
    "LATEST_RUN_NOT_RUN": Rule("REVIEW_REQUIRED", "readiness/latest_runs", "Test not run in this release",
                               "Every P0 and P1 test has been run in this release"),
    "STALE_TEST": Rule("REVIEW_REQUIRED", "impact/stale_tests", "Passing test may be out of date",
                        "Every P0 and P1 test's last pass is known to follow its requirement's current version and agreed changes"),
    "OPEN_MINOR_DEFECT": Rule("INFO", "readiness/open_defects", "Open minor defect",
                              "No requirement in scope has an open S3 or S4 defect"),
    "UNCLEAR_CRITERIA": Rule("INFO", "", "Unclear acceptance criteria",
                             "Every rated criterion in scope can be tested as written. An AI model rated them, so this never affects the decision"),
}


def rule_results(result: Readiness, project: str = PROJECT) -> list[dict]:
    """Every rule with the rows it returned. All of them ran, so no rows means it passed.
    The first evidence ID is the row the rule is about: a defect, a requirement or a test."""
    rows = {name: [r["evidence"][0] for r in result.reasons if r["rule"] == name] for name in RULES}
    # A rule's outcome is the worst impact it gave: all of its rows accepted reads "Risk accepted".
    worst = {name: min((r["impact"] for r in result.reasons if r["rule"] == name),
                       key=IMPACT_ORDER.index, default="PASS") for name in RULES}
    if worst["UNCLEAR_CRITERIA"] == "PASS" and result.unrated:   # not looked at isn't clear
        worst["UNCLEAR_CRITERIA"] = "NOT_RATED"
    return [{"name": name, "rule": rule, "rows": list(dict.fromkeys(rows[name])), "outcome": worst[name]}
            for name, rule in RULES.items()
            if name != "CRITERION_NOT_TESTED" or project in CRITERIA_RULE]   # not run isn't passed


def stored_summary(conn: Connection, result: Readiness, project: str) -> dict | None:
    """The latest AI summary for the release, shaped for the page (W6-02 D7). Display only:
    writing one is web/summary_update.py, and the decision shown is always the rules'.
    out_of_date: the reasons changed since it was written, so it explains another decision."""
    stored = readiness_summary.latest(conn, result.release, project)
    if stored is None:
        return None
    view = {"id": stored["id"], "cost_usd": readiness_summary.cost_of(conn, stored),
            "status": stored["status"], "created_at": stored["created_at"],
            "decision": stored["decision"], "problems": stored["problems"], "error": stored["error"],
            "out_of_date": stored["fingerprint"] != readiness_summary.fingerprint(result),
            "info_count": stored["info_count"], "sections": [], "not_covered": [], "flags": 0}
    if stored["summary"] is None or stored["status"] in ("BLOCKED", "ERROR"):
        return view
    flags = {v["claim"]: v for v in stored["verdicts"] if v["verdict"] != "SUPPORTED" or v["softens"]}
    cited = {i for key in readiness_summary.HEADINGS for claim in stored["summary"][key]
             for i in readiness_summary.resolve(claim["cites"], stored["pack"])}
    # Rows have item pages; a release links to its page; chunk, change and RA IDs are text.
    links = {i: href_for(i, project) for i in items.kinds(conn, cited, project)}
    links[result.release] = in_project(f"/releases/{quote(result.release)}", project)
    n = 0
    for key, heading in readiness_summary.HEADINGS.items():
        claims = []
        for claim in stored["summary"][key]:
            n += 1
            ids = readiness_summary.resolve(claim["cites"], stored["pack"])
            claims.append({"text": claim["text"], "flag": flags.get(n), "ids": [(i, links.get(i)) for i in ids]})
        view["sections"].append({"heading": heading, "claims": claims})
    view["not_covered"] = stored["summary"]["not_covered"]
    view["flags"] = len(flags)
    return view


def in_scope(conn: Connection, release: str, project: str) -> set[str]:
    return set(conn.execute(text("""
        SELECT r.external_id FROM release_scope rs JOIN requirement r ON r.id = rs.requirement_id
        JOIN release rel ON rel.id = rs.release_id JOIN project p ON p.id = rel.project_id
        WHERE p.key = :project AND rel.external_id = :release AND rs.in_scope"""),
        {"project": project, "release": release}).scalars())


def release_page(request: Request, conn: Connection, release: str, *, risk: tuple[str, str] | None = None,
                 refused: str = "", form: dict | None = None) -> HTMLResponse:
    """What has to be cleared, each with its next step. `risk` opens the form for one reason."""
    project, form = request.state.project.key, form or {}
    result = release_or_404(conn, release, project)
    rows = [r for group in reasons.reason_rows(conn, release, result.reasons, project).values() for r in group]
    by_impact = {i: [r for r in rows if r.impact == i] for i in IMPACT_ORDER}
    asked = None
    if risk:
        asked = next((r for r in rows if (r.rule, r.item) == risk), None)
        if asked is None:
            raise HTTPException(404, f"The rules give no such reason for {risk[1]} in {release}. It may be resolved.")
    scope = in_scope(conn, release, project)
    history = risk_acceptance.history(conn, release, project)
    # The address can only name what is on record: an old one never says "accepted" of a risk withdrawn since.
    latest = history[-1] if history else None
    done = latest if latest and request.query_params.get("risk") == str(latest["id"]) else None
    response = page(
        request, "readiness.html", conn, release=release, result=result, tab="readiness",
        blocking=by_impact["BLOCKED"], review=by_impact["REVIEW_REQUIRED"], accepted=by_impact["ACCEPTED_RISK"],
        minor=[r for r in by_impact["INFO"] if r.rule != "UNCLEAR_CRITERIA"],
        unclear=[r for r in by_impact["INFO"] if r.rule == "UNCLEAR_CRITERIA"],
        rules=rule_results(result, project), summary=stored_summary(conn, result, project), ambiguity=result.ambiguity,
        reviews=[d for d in decisions(conn, project=project) if d["requirement"] in scope], risks=history[::-1],
        asked=asked, done=done, refused=refused, form=form,
        reviewer=form.get("reviewer") or remembered_reviewer(request))
    if refused:
        response.status_code = 409
    return response


@app.get("/p/{project}/releases/{release}", response_class=HTMLResponse)
def release_readiness(request: Request, release: str, project: str = Depends(known_project),
                      conn: Connection = Depends(db)):
    return release_page(request, conn, release)


@app.get("/p/{project}/releases/{release}/risk/{rule}/{item:path}", response_class=HTMLResponse)
def risk_form(request: Request, release: str, rule: str, item: str, project: str = Depends(known_project),
              conn: Connection = Depends(db)):
    """The release page with one risk open: to accept it, or to withdraw an acceptance."""
    return release_page(request, conn, release, risk=(rule, item))


@app.post("/p/{project}/releases/{release}/risk/{rule}/{item:path}", response_class=HTMLResponse)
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
            new = risk_acceptance.record(tx, release, rule, item, accepted_by=reviewer_in(form),
                                         reason=form.get("note", ""), action=action, project=project)
        response = RedirectResponse(in_project(f"/releases/{quote(release)}?risk={new}", project), status_code=303)
    except risk_acceptance.AcceptanceError as e:
        response = release_page(request, conn, release, risk=(rule, item), refused=str(e), form=form)
    remember_reviewer(response, reviewer_in(form))
    return response


@app.get("/p/{project}/releases/{release}/coverage", response_class=HTMLResponse)
def release_coverage(request: Request, release: str, project: str = Depends(known_project),
                     conn: Connection = Depends(db)):
    """Coverage by priority, then the requirement and AC gaps behind the numbers."""
    result = release_or_404(conn, release, project)
    # Which gaps block is the readiness rule's answer, not a second definition here.
    blocking = {r["requirement"] for r in result.reasons
                if r["rule"] in BLOCKING_GAP_RULES and r["impact"] == "BLOCKED"}   # accepted gaps don't block
    gaps = requirement_gaps(conn, release, project)
    by_priority = [{**p, "blocking": sum(g["priority"] == p["priority"] and g["requirement"] in blocking
                                         for g in gaps)}
                   for p in coverage(conn, release, project)]
    acs = ac_gaps(conn, release, project)
    hygiene = test_hygiene(conn, project)
    return page(request, "coverage.html", conn, release=release, result=result, tab="coverage",
                by_priority=by_priority,
                blocking=reasons.gap_rows(conn, [g for g in gaps if g["requirement"] in blocking], project),
                others=reasons.gap_rows(conn, [g for g in gaps if g["requirement"] not in blocking], project),
                approved=reasons.criteria_by_requirement(
                    conn, [a for a in acs if a["category"] == "GAP"], "test", project),
                drafts=reasons.criteria_by_requirement(
                    conn, [a for a in acs if a["category"] == "NOT_READY"], "ac", project),
                inactive=[t for t in hygiene if t["issue"] == "NOT_ACTIVE_LINKED"],
                orphans=[t for t in hygiene if t["issue"] == "ORPHAN"])


def reasons_naming(conn: Connection, item: str, project: str) -> list[dict]:
    """Every readiness reason, in any release, about this item or with it as evidence."""
    results = [assess(conn, row["release"], project)
               for row in run_sql(conn, "releases", project=project)]
    return [{**reason, "release": result.release, "decision": result.decision}
            for result in results for reason in result.reasons
            if item == reason["requirement"] or item in reason["evidence"]]


@app.get("/p/{project}/items/{item:path}", response_class=HTMLResponse)   # an ID may hold a slash (Set B)
def item_page(request: Request, item: str, project: str = Depends(known_project),
              conn: Connection = Depends(db)):
    """One requirement, AC, test, defect, run or trace link: its record and its trace."""
    rec = items.record(conn, item, project)
    if rec is None:
        if own_page := items.own_page(conn, item, project):
            return RedirectResponse(in_project(own_page, project))
        raise HTTPException(404, f"unknown item {item}")
    kind = rec["kind"]
    context = {"item": item, "rec": rec, "related": items.related(conn, item, kind, project),
               "reasons": reasons_naming(conn, item, project), "rules_map": RULES}
    if context["reasons"]:
        context["effects"] = [(r, reasons.reason_rows(conn, r["release"], [r], project)[r["rule"]][0])
                              for r in context["reasons"]]
        for r, row in context["effects"]:
            if r["rule"] == "UNCLEAR_CRITERIA":   # the release page lists the IDs; here is why
                row.more = r["detail"].partition(". ")[2]
        # The reason the page leads with: the worst one, in the release the reader came from if any.
        lead = min(context["reasons"], key=lambda r: (r["release"] != chosen_release(request, project),
                                                      IMPACTS.index(r["impact"])))
        file = RULES[lead["rule"]].sql
        context["lead"] = lead
        if file:
            context["query"] = {"file": f"sql/{file}.sql", "text": (SQL_DIR / f"{file}.sql").read_text()}
    if kind == "REQ":
        # One row per AC and test, with what the test's latest run showed.
        runs = {r["test"]: r for r in requirement_evidence(conn, item, project)}
        context["trace"] = [row | runs.get(row["test"], {})
                            for row in requirement_chain(conn, item, project)]
        context["trail"] = items.trail(conn, item, context["trace"], project)
        context["agent_tests"] = agent_runs.can_start(conn, item, project=project).eligible_tests
        context["step"] = next((row for r, row in context.get("effects", ())
                                if r["rule"].startswith("UNCOVERED") and row.href != href_for(item, project)), None)
    if kind == "AC":
        # The requirement's coverage path, cut down to this AC; an untested AC has one empty row.
        context["tests"] = [row for parent in context["related"]
                            for row in requirement_chain(conn, parent["item"], project)
                            if row["ac"] == item and row["test"]]
    if kind in ("TC", "DEF"):
        context["upstream"] = trace_upstream(conn, item, project)
    if kind == "TC":
        context |= {"runs": items.test_runs(conn, item, project),
                    "defects": items.test_defects(conn, item, project)}
    title_ids = [r["item"] for r in context["related"]]
    if "trace" in context:
        title_ids += [t["ac"] for t in context["trace"] if t.get("ac")]
        title_ids += [t["test"] for t in context["trace"] if t.get("test")]
    context["item_titles"] = items.titles(conn, title_ids, project)
    if "trail" in context:      # what a run would cost, beside the link that leads to its free preview
        context["draft_cost"] = drafting.KINDS["test"].cost
    return page(request, "item.html", conn, **context)


def main() -> None:
    """`uv run serve`: the reviewer view on http://localhost:8000."""
    import uvicorn

    uvicorn.run("delivery_assurance.web.app:app", host="127.0.0.1", port=8000, reload=True)
