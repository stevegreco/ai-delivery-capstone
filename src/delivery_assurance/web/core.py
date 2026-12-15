"""What every page module shares: the database, the templates and their display helpers."""

import json
import re
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from functools import cache
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote

from fastapi import Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import Connection, Engine

from delivery_assurance.db import get_engine
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_queue import ac_rows, test_rows
from delivery_assurance.traceability import run_sql

PROJECT = "REFERENCE"  # the reviewer view shows the reference dataset (ADR 0002)
HERE = Path(__file__).parent
TAPROOT = HERE.parents[2] / "ui" / "node_modules" / "@taproot-ds"
templates = Jinja2Templates(directory=HERE / "templates")


@cache
def engine() -> Engine:
    """One engine (and its connection pool) for the whole app."""
    return get_engine()


def db() -> Iterator[Connection]:
    """A connection for one request, closed when the response is sent."""
    with engine().connect() as conn:
        yield conn


def writer() -> Callable[[], AbstractContextManager[Connection]]:
    """For pages that record something: `with begin() as conn`. One transaction, committed
    when the block ends and before the page redirects; any exception means nothing was written."""
    return engine().begin


async def read_form(request: Request) -> dict[str, str]:
    """Posted fields by name. Parsed by hand (plain text fields only) rather than adding
    python-multipart for FastAPI's Form()."""
    form = parse_qs((await request.body()).decode(), keep_blank_values=True)
    return {name: values[0].replace("\r\n", "\n") for name, values in form.items()}


REVIEWER_COOKIE = "reviewer"


def reviewer_in(form: dict) -> str:
    """The name typed on a decision form (D1). A claim, not a login."""
    return " ".join(form.get("reviewer", "").split())


def remember_reviewer(response: Response, name: str) -> None:
    if name:
        response.set_cookie(REVIEWER_COOKIE, quote(name), max_age=365 * 24 * 60 * 60,
                            httponly=True, samesite="strict")


def remembered_reviewer(request: Request) -> str:
    return unquote(request.cookies.get(REVIEWER_COOKIE, ""))


def from_this_app(request: Request) -> bool:
    """W8-05, D5: a browser says which site a POST comes from. Only the app's own pages may
    record a decision or spend money; another site open in the same browser may not."""
    return request.headers.get("origin") == f"{request.url.scheme}://{request.headers.get('host')}"


def page(request: Request, name: str, conn: Connection, **context) -> HTMLResponse:
    """Render a page. The connection is for the header: the releases and the drafts waiting."""
    ensure_review_tables(conn)
    site = {"releases": [r["release"] for r in run_sql(conn, "releases", project=PROJECT)],
            "waiting": len(ac_rows(conn)) + len(test_rows(conn))}
    return templates.TemplateResponse(request, name, {"site": site, **context})


# --- Template helpers: how IDs and impacts look. Display only, no decisions. ---

# Impact or decision -> ds-badge variant. The badge text always names the state,
# so meaning never rests on color alone (component.badge#not-color-alone).
BADGE = {"BLOCKED": "danger", "REVIEW_REQUIRED": "warning", "READY": "success", "INFO": "info",
         # grounded-answer status (W5-01) and the judge's per-claim verdict
         "OK": "success", "FLAGGED": "warning", "ERROR": "danger",
         "SUPPORTED": "success", "PARTIAL": "warning", "UNSUPPORTED": "danger",
         # review decisions (W8-05)
         "APPROVE": "success", "APPROVED": "success", "REJECT": "danger", "REJECTED": "danger",
         "EDIT": "info", "EDITED": "info",
         # golden results and verdicts
         "PASS": "success", "FAIL": "danger", "AGREE": "success", "REASSIGN": "info",
         "DISPUTE": "warning"}


RELEASE_ID = re.compile(r"R\d+\.\d+")


def href_for(item: str) -> str:
    """Where an evidence ID leads: a release page, or the item page for REQ/TC/DEF/EX/AC."""
    if RELEASE_ID.fullmatch(item):
        return f"/releases/{item}"
    return f"/items/{item}"


def app_file(name: str) -> str:
    """A file in static/, with a version that changes when it does, so a browser never shows
    new pages with an old stylesheet or script."""
    return f"/static/app/{name}?v={int((HERE / 'static' / name).stat().st_mtime)}"


@cache
def taproot_url(package: str) -> str:
    """Where one design system package is served. The version is in the path, so after an
    upgrade a browser can't go on using the old files it kept."""
    if not TAPROOT.exists():
        raise RuntimeError("Design system packages missing: run `pnpm install` in ui/.")
    version = json.loads((TAPROOT / package / "package.json").read_text())["version"]
    return f"/static/{package}/{version}"


templates.env.globals.update(badge=lambda s: BADGE.get(s, "default"), href_for=href_for,
                             app_file=app_file, taproot_url=taproot_url)
