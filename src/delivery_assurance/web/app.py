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

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import Connection, Engine

from delivery_assurance.db import get_engine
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
BADGE = {"BLOCKED": "danger", "REVIEW_REQUIRED": "warning", "READY": "success", "INFO": "info"}


RELEASE_ID = re.compile(r"R\d+\.\d+")


def href_for(item: str) -> str:
    """Where an evidence ID leads: a release page, or the item page for REQ/TC/DEF/EX/AC."""
    if RELEASE_ID.fullmatch(item):
        return f"/releases/{item}"
    return f"/items/{item}"


templates.env.globals.update(badge=lambda s: BADGE.get(s, "default"), href_for=href_for)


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
    if kind in ("TC", "DEF"):
        context["upstream"] = trace_upstream(conn, item, PROJECT)
    if kind == "TC":
        context |= {"runs": items.test_runs(conn, item, PROJECT),
                    "defects": items.test_defects(conn, item, PROJECT)}
    return page(request, "item.html", **context)


def main() -> None:
    """`uv run serve`: the reviewer view on http://localhost:8000."""
    import uvicorn

    uvicorn.run("delivery_assurance.web.app:app", host="127.0.0.1", port=8000, reload=True)
