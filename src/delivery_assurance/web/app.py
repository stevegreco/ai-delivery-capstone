"""Reviewer view (W8-01, ADR 0008): FastAPI pages rendered from Jinja templates.

The routes decide nothing. Each one calls a function the CLI and tests already use
(readiness.assess, traceability.*) and hands the rows to a template. The look comes
from the @taproot-ds web components and tokens, served as static files from ui/.
"""

import re
from collections import Counter
from collections.abc import Iterator
from functools import cache
from itertools import groupby
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import Connection, Engine
from starlette.exceptions import HTTPException as StarletteHTTPException

from delivery_assurance.db import get_engine
from delivery_assurance.grounding import Grounded, build_pack, ground
from delivery_assurance.readiness import Readiness, assess
from delivery_assurance.traceability import (ac_gaps, requirement_chain, requirement_evidence,
                                             requirement_gaps, run_sql, test_hygiene,
                                             trace_upstream)
from delivery_assurance.web import items

PROJECT = "REFERENCE"  # the reviewer view shows the reference dataset (ADR 0002)
HERE = Path(__file__).parent
ROOT = HERE.parents[2]
TAPROOT = ROOT / "ui" / "node_modules" / "@taproot-ds"

if not TAPROOT.exists():
    raise RuntimeError("Design system packages missing: run `pnpm install` in ui/.")

app = FastAPI(title="Delivery assurance: reviewer view")
app.mount("/static/app", StaticFiles(directory=HERE / "static"), name="app_static")
# pnpm links packages through symlinks; mount the real folders so StaticFiles serves them.
app.mount("/static/wc", StaticFiles(directory=(TAPROOT / "web-components").resolve()), name="wc")
app.mount("/static/tokens", StaticFiles(directory=(TAPROOT / "tokens").resolve()), name="tokens")
templates = Jinja2Templates(directory=HERE / "templates")


@cache
def engine() -> Engine:
    """One engine (and its connection pool) for the whole app."""
    return get_engine()


def db() -> Iterator[Connection]:
    """A connection for one request, closed when the response is sent."""
    with engine().connect() as conn:
        yield conn


def page(request: Request, name: str, **context) -> HTMLResponse:
    return templates.TemplateResponse(request, name, context)


# --- Template helpers: how IDs and impacts look. Display only, no decisions. ---

# Impact or decision -> ds-badge variant. The badge text always names the state,
# so meaning never rests on color alone (component.badge#not-color-alone).
BADGE = {"BLOCKED": "danger", "REVIEW_REQUIRED": "warning", "READY": "success", "INFO": "info",
         # grounded-answer status (W5-01) and the judge's per-claim verdict
         "OK": "success", "FLAGGED": "warning", "ERROR": "danger",
         "SUPPORTED": "success", "PARTIAL": "warning", "UNSUPPORTED": "danger"}


RELEASE_ID = re.compile(r"R\d+\.\d+")


def href_for(item: str) -> str:
    """Where an evidence ID leads: a release page, or the item page for REQ/TC/DEF/EX/AC."""
    if RELEASE_ID.fullmatch(item):
        return f"/releases/{item}"
    return f"/items/{item}"


def css_version() -> int:
    """Changes when app.css does, so a browser never shows new pages with an old stylesheet."""
    return int((HERE / "static" / "app.css").stat().st_mtime)


templates.env.globals.update(badge=lambda s: BADGE.get(s, "default"), href_for=href_for,
                             css_version=css_version)


@app.exception_handler(StarletteHTTPException)
def error_page(request: Request, exc: StarletteHTTPException) -> HTMLResponse:
    """Errors as a page with a way back, instead of raw JSON. The status code is kept."""
    return templates.TemplateResponse(request, "error.html", {"error": exc},
                                      status_code=exc.status_code, headers=exc.headers)


# --- Pages ----------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def home(request: Request, conn: Connection = Depends(db)):
    """Every release with its readiness decision and reason counts."""
    releases = []
    for row in run_sql(conn, "releases", project=PROJECT):
        result = assess(conn, row["release"], PROJECT)
        counts = Counter(r["impact"] for r in result.reasons)
        releases.append({**row, "decision": result.decision, "counts": counts})
    return page(request, "home.html", releases=releases)


def release_or_404(conn: Connection, release: str) -> Readiness:
    try:
        return assess(conn, release, PROJECT)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@app.get("/releases/{release}", response_class=HTMLResponse)
def release_readiness(request: Request, release: str, conn: Connection = Depends(db)):
    """The decision, the rules that fired, and every reason with links to its evidence."""
    result = release_or_404(conn, release)
    rule_counts = Counter((r["impact"], r["rule"]) for r in result.reasons)
    by_impact = {impact: list(group)
                 for impact, group in groupby(result.reasons, key=lambda r: r["impact"])}
    return page(request, "readiness.html", result=result, rule_counts=rule_counts,
                by_impact=by_impact, tab="readiness")


@app.get("/releases/{release}/coverage", response_class=HTMLResponse)
def release_coverage(request: Request, release: str, conn: Connection = Depends(db)):
    """Coverage by priority, then the requirement and AC gaps behind the numbers."""
    result = release_or_404(conn, release)
    acs = ac_gaps(conn, release, PROJECT)
    return page(request, "coverage.html", result=result, tab="coverage",
                by_priority=run_sql(conn, "coverage_by_priority", release=release, project=PROJECT),
                req_gaps=requirement_gaps(conn, release, PROJECT),
                ac_gap_rows=[a for a in acs if a["category"] == "GAP"],
                drafts=[a for a in acs if a["category"] == "NOT_READY"],
                hygiene=test_hygiene(conn, PROJECT))


@app.get("/items/{item}", response_class=HTMLResponse)
def item_page(request: Request, item: str, conn: Connection = Depends(db)):
    """One requirement, AC, test, defect, run or trace link: its record and its trace."""
    rec = items.record(conn, item, PROJECT)
    if rec is None:
        raise HTTPException(404, f"unknown item {item}")
    kind = rec["kind"]
    context = {"item": item, "rec": rec, "related": items.related(conn, item, kind)}
    if kind == "REQ":
        context |= {"chain": requirement_chain(conn, item, PROJECT),
                    "evidence": requirement_evidence(conn, item, PROJECT)}
    if kind == "AC":
        # The requirement's coverage path, cut down to this AC; an untested AC has one empty row.
        context["tests"] = [row for parent in context["related"]
                            for row in requirement_chain(conn, parent["item"], PROJECT)
                            if row["ac"] == item and row["test"]]
    if kind in ("TC", "DEF"):
        context["upstream"] = trace_upstream(conn, item, PROJECT)
    if kind == "TC":
        context |= {"runs": items.test_runs(conn, item, PROJECT),
                    "defects": items.test_defects(conn, item, PROJECT)}
    return page(request, "item.html", **context)


# --- Ask: grounded answers (W5-01), in two steps so retrieval is visible on its own ---

@app.get("/ask", response_class=HTMLResponse)
def ask(request: Request, q: str = "", archived: bool = False, conn: Connection = Depends(db)):
    """Step 1, free: the evidence pack the search finds. No model call.

    A GET, so a search can be bookmarked and reloaded at no cost.
    """
    pack = build_pack(conn, q, include_archived=archived) if q.strip() else None
    return page(request, "ask.html", q=q, archived=archived, pack=pack, grounded=None)


@app.post("/ask", response_class=HTMLResponse)
async def ask_answer(request: Request):
    """Step 2, paid: answer from the pack, check citations, judge support (1-2 calls).

    A POST, so reloading the page asks before paying again. The form body is parsed
    by hand (two plain fields) rather than adding python-multipart for Form().
    """
    form = parse_qs((await request.body()).decode())
    q = form.get("q", [""])[0].strip()
    archived = form.get("archived", [""])[0] == "true"
    if not q:
        raise HTTPException(400, "Enter a question.")
    grounded = await run_in_threadpool(answer_question, q, archived)
    return page(request, "ask.html", q=q, archived=archived, pack=grounded.pack,
                grounded=grounded, verdicts={v.claim: v for v in grounded.verdicts},
                calls=[c for c in (grounded.answer_call, grounded.judge_call) if c])


def answer_question(q: str, archived: bool) -> Grounded:
    """The same flow as `uv run ground`: pack, answer, check, judge, record."""
    with engine().connect() as conn:
        pack = build_pack(conn, q, include_archived=archived)
    return ground(pack, engine=engine())


def main() -> None:
    """`uv run serve`: the reviewer view on http://localhost:8000."""
    import uvicorn

    uvicorn.run("delivery_assurance.web.app:app", host="127.0.0.1", port=8000, reload=True)
