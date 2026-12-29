"""What every page module shares: the database, the templates and their display helpers."""

import json
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, quote, unquote

from fastapi import Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from sqlalchemy import Connection, Engine, text

from delivery_assurance.ac_generation import PLACEHOLDER
from delivery_assurance.agent_runs import count_waiting
from delivery_assurance.db import get_engine
from delivery_assurance.readiness import Readiness, assess
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_queue import ac_rows, item_ref, requested, stale_approvals, test_rows
from delivery_assurance.traceability import run_sql
from delivery_assurance.web.nav import MORE, NAV, current
from delivery_assurance.web.palettes import PALETTES

# Ask, the release summary and the test agent work on this project only (W8-09). The project's own
# pages live under /p/{project}/ and take theirs from the address.
PROJECT = "REFERENCE"
# Projects AI may draft for, whose drafts are reviewed here (W8-21). Drafts cite the reference documents, so only a
# project written for those documents belongs here. Sets A to C have documents of their own.
DRAFTING = (PROJECT, "DEMO")
FIRST = "DEMO"      # what a new visitor sees
HERE = Path(__file__).parent
TAPROOT = HERE.parents[2] / "ui" / "node_modules" / "@taproot-ds"
templates = Jinja2Templates(directory=HERE / "templates")


_opening = Lock()


def engine() -> Engine:
    """One engine (and its connection pool) for the whole app. Requests run on several threads, so
    the first ones wait here instead of each creating the tables."""
    with _opening:
        return open_engine()


@cache
def open_engine() -> Engine:
    """Missing tables are created here, once, and committed. A page that created them in its own open
    transaction would make a background run, which has its own connection, wait for the page forever.
    """
    found = get_engine()
    with found.begin() as conn:
        ensure_review_tables(conn)
    return found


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


@dataclass(frozen=True)
class Project:
    key: str     # in addresses and queries, e.g. SET_A
    name: str    # e.g. "Set A: Jira product delivery"

    @property
    def short(self) -> str:
        return self.name.partition(":")[0].removesuffix(" CSVs")


REFERENCE = Project(PROJECT, "Reference")   # for an error page, which may have no database


def projects(conn: Connection) -> dict[str, Project]:
    """Every loaded project by key, in the order they were loaded."""
    return {r.key: Project(r.key, r.name)
            for r in conn.execute(text("SELECT key, name FROM project ORDER BY id"))}


def known_project(request: Request, project: str, conn: Connection = Depends(db)) -> str:
    """The project in the address, checked. Every /p/{project}/ route depends on this, and
    `page` reads it back, so a page's links stay in its project."""
    found = projects(conn).get(project)
    if found is None:
        raise HTTPException(404, f"unknown project {project}")
    request.state.project = found
    return project


def release_or_404(conn: Connection, release: str, project: str) -> Readiness:
    try:
        return assess(conn, release, project)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


PROJECT_COOKIE = "project"


def last_project(request: Request, conn: Connection, first: str = PROJECT) -> str:
    """The project whose pages were opened last, for pages that aren't about one project.
    Someone who hasn't opened any gets `first`."""
    loaded = projects(conn)
    key = request.cookies.get(PROJECT_COOKIE, "")
    return key if key in loaded else first if first in loaded else PROJECT


def chosen_release(request: Request, project: str = PROJECT) -> str:
    """The release opened last in this project, or "" for all of them. Only for navigation:
    never trust it as an ID."""
    return request.cookies.get(f"release-{project}", "")


def working_in(request: Request, conn: Connection, about: str = "") -> str:
    """The project a review or drafting page is about: its draft's or criterion's, or else the project opened
    last, if AI may draft for it. `page` reads it back."""
    last = last_project(request, conn)
    key = about or (last if last in DRAFTING else PROJECT)
    request.state.working = projects(conn).get(key, REFERENCE)
    return key


def drafts_to_check(conn: Connection, project: str = PROJECT) -> int:
    """How many drafts /review opens with: the ones people asked for (W8-28)."""
    refs = {item_ref("ac", r["id"]) for r in ac_rows(conn, project=project)}
    refs |= {item_ref("test", r["id"]) for r in test_rows(conn, project=project)}
    return len(refs & requested(conn, project))


def page(request: Request, name: str, conn: Connection, *, project: str | None = None,
         release: str | None = None, **context) -> HTMLResponse:
    """Render a page. The connection is for the shell: the releases and the drafts waiting.

    The project comes from the address, or from `working_in`. Without either, the page is about the
    reference project unless it names another with `project`.

    A page about one release (or, with "", about all of them) says so with `release`, and that
    choice is kept for the pages that aren't about a release.
    """
    ensure_review_tables(conn)
    loaded = projects(conn)
    addressed = getattr(request.state, "project", None)
    working = getattr(request.state, "working", None)
    about = addressed or working or loaded.get(project or PROJECT, REFERENCE)
    before = loaded.get(last_project(request, conn), REFERENCE)
    follows = addressed or (working and before.key in DRAFTING)   # opening it changes the project looked at
    releases = [r["release"] for r in run_sql(conn, "releases", project=about.key)]
    chosen = chosen_release(request, about.key) if release is None else release
    drafting = about.key in DRAFTING
    site = {"project": about, "releases": releases, "release": chosen if chosen in releases else "",
            # Set on a page that can't show the project it was opened from, so the page can say so.
            "came_from": before if not follows and before != about else None,
            "changes": conn.execute(text(
                "SELECT count(*) FROM requirement_change c JOIN project p ON p.id = c.project_id "
                "WHERE p.key = :project"), {"project": about.key}).scalar_one(),
            "waiting": drafts_to_check(conn, about.key) if drafting else 0,
            "agent_waiting": count_waiting(conn) if about.key == PROJECT else 0,
            "stale": len(stale_approvals(conn, about.key)) if drafting else 0}
    SHOWN.set((about.key, frozenset(releases)))
    AI_ITEMS.set(ai_items(conn, about.key))
    response = templates.TemplateResponse(request, name, {"site": site, **context})
    if follows:
        response.set_cookie(PROJECT_COOKIE, about.key, httponly=True, samesite="lax")
    if release is not None:
        response.set_cookie(f"release-{about.key}", release, httponly=True, samesite="lax")
    return response


# --- Template helpers: how IDs and impacts look. Display only, no decisions. ---

# Impact or decision -> ds-badge variant. The badge text always names the state,
# so meaning never rests on color alone (component.badge#not-color-alone). "info" is violet, which
# this app keeps for text an AI wrote (labels.html), so no status uses it.
BADGE = {"BLOCKED": "danger", "REVIEW_REQUIRED": "warning", "READY": "success", "INFO": "default",
         "READY_WITH_RISK": "warning", "ACCEPTED_RISK": "default",
         # grounded-answer status (W5-01) and the judge's per-claim verdict
         "OK": "success", "FLAGGED": "warning", "ERROR": "danger",
         "SUPPORTED": "success", "PARTIAL": "warning", "UNSUPPORTED": "danger",
         # review decisions (W8-05)
         "APPROVE": "success", "APPROVED": "success", "REJECT": "danger", "REJECTED": "danger",
         "EDIT": "default", "EDITED": "default",
         # golden results and verdicts
         "PASS": "success", "FAIL": "danger", "AGREE": "success", "REASSIGN": "default",
         "DISPUTE": "warning",
         # item and execution statuses
         "ACTIVE": "success", "DRAFT": "warning", "NEEDS_REVIEW": "warning",
         "IMPLEMENTING": "warning", "PROPOSED": "default",
         "OPEN": "danger", "IN_PROGRESS": "warning", "FIXED": "success", "RESOLVED": "success",
         "CLOSED": "default", "P0": "danger", "P1": "warning", "P2": "default", "P3": "default"}

# Stored database codes -> plain-English labels shown in badges, headings and tables.
LABEL = {
    "BLOCKED": "Blocked",
    "REVIEW_REQUIRED": "Needs review",
    "READY": "Ready",
    "READY_WITH_RISK": "Ready with accepted risk",
    "ACCEPTED_RISK": "Risk accepted",
    "INFO": "For information",
    "PASS": "Pass",
    "FAIL": "Fail",
    "NOT_RUN": "Not run",
    "NOT_RATED": "Not fully rated",
    "OK": "Passed",
    "FLAGGED": "Flagged",
    "EDITED": "Edited",
    "ERROR": "Error",
    "SUPPORTED": "Supported",
    "PARTIAL": "Partially supported",
    "PROPOSED": "Proposed",
    "IMPLEMENTING": "In progress",
    "REQUESTED": "Requested",
    "UNSUPPORTED": "Not supported",
    "APPROVE": "Approved",
    "APPROVED": "Approved",
    "REJECT": "Rejected",
    "REJECTED": "Rejected",
    "EDIT": "Edited",
    "AGREE": "Agreed",
    "REASSIGN": "Reassigned",
    "DISPUTE": "Disputed",
    "DRAFT": "Draft",
    "REVIEW": "In review",
    "PENDING_REVIEW": "Pending review",
    "ACTIVE": "Active",
    "NEEDS_REVIEW": "Needs review",
    "DEPRECATED": "Deprecated",
    "RETIRED": "Retired",
    "SUPERSEDED": "Replaced",
    "OPEN": "Open",
    "IN_PROGRESS": "In progress",
    "IN_TEST": "In test",
    "DONE": "Done",
    "FIXED": "Fixed",
    "RESOLVED": "Resolved",
    "CLOSED": "Closed",
    "CURRENT": "Current",
    "ARCHIVED": "Archived",
    "HUMAN": "Human",
    "AI_APPROVED": "AI (approved)",
    "AI_SUGGESTED": "AI (suggested)",
    "TESTABLE": "Clear and testable",
    "AMBIGUOUS": "Ambiguous",
    "UNTESTABLE": "Not testable",
    "INCOMPLETE": "Incomplete",
    "NO_CITATION": "Missing citation",
    "UNKNOWN_CITATION": "Citation not in pack",
    "NOT_IN_PACK": "Source never given to the AI",
    "CHUNK_MISSING": "Source no longer exists",
    "SOURCE_MISSING": "Source no longer exists",
    "UNSOURCED_NUMBER": "Number not in sources",
    "BAD_VALUE": "Value doesn't match its source",
    "UNKNOWN_ENDPOINT": "Endpoint not cited",
    "UNKNOWN_STATUS": "Status code not in the API spec",
    "PLACEHOLDER": "Placeholder text",
    "VERIFIES": "Verifies",
    "COVERS": "Covers",
    "POSITIVE": "Positive",
    "NEGATIVE": "Negative",
    "BOUNDARY": "Boundary",
    "SECURITY": "Security",
    "REGRESSION": "Regression",
    "FAILURE_RECOVERY": "Failure recovery",
    "FUNCTIONAL": "Functional",
    "NON_FUNCTIONAL": "Non-functional",
    "API": "API",
    "UI": "UI",
}


def label(code: str | None) -> str:
    """Plain-English text for a stored status or verdict code."""
    if not code:
        return "-"
    return LABEL.get(code, code)


def mark_gaps(value: str) -> Markup:
    """Highlight each <placeholder> an AI draft left open. Everything else is escaped."""
    out, at = Markup(""), 0
    for gap in PLACEHOLDER.finditer(value):
        out += Markup('{}<mark class="gap">{}</mark>').format(value[at:gap.start()], gap.group())
        at = gap.end()
    return out + value[at:]


def shorten(value: str | None, limit: int = 110) -> str:
    """Trim a long criterion or title to a one-line preview."""
    if not value:
        return ""
    flat = " ".join(value.split())
    return flat if len(flat) <= limit else flat[:limit - 1].rstrip() + "…"


# The project being drawn and its releases, for the links in templates: a macro has no access to
# the page's own variables. `page` sets it for one request; Python code names the project instead.
SHOWN: ContextVar[tuple[str, frozenset[str]]] = ContextVar("shown", default=(PROJECT, frozenset()))


# Criteria and tests that AI wrote in that project, with who approved each (W8-28). They sit in the same
# lists as loaded ones, so every template can ask. `page` sets it for one request.
AI_ITEMS: ContextVar[dict[str, str]] = ContextVar("ai_items", default={})


def ai_items(conn: Connection, project: str) -> dict[str, str]:
    """External ID -> who approved it, for each core criterion and test with an AI origin."""
    return {r.id: r.person for r in conn.execute(text(" UNION ALL ".join(
        f"SELECT x.external_id AS id, coalesce(x.approved_by, 'nobody yet') AS person FROM {table} x "
        "JOIN project p ON p.id = x.project_id AND p.key = :project WHERE x.origin <> 'HUMAN'"
        for table in ("acceptance_criterion", "test_case"))), {"project": project})}


def ai_approver(item: str | None) -> str:
    """Who approved this item, if AI wrote it. "" for a loaded one."""
    return AI_ITEMS.get().get(item or "", "")


def in_project(path: str, project: str | None = None) -> str:
    """The address of one of a project's own pages: /releases, /items, /changes, /traceability."""
    return f"/p/{project or SHOWN.get()[0]}{path}"


def href_for(item: str, project: str | None = None) -> str:
    """Where an ID leads: a release page, or the item page. The item page passes a release or
    change it is given on to its own page."""
    shown, releases = SHOWN.get()
    kind = "releases" if project in (None, shown) and item in releases else "items"
    return in_project(f"/{kind}/{quote(item)}", project)


def is_reference() -> bool:
    """Whether the page may offer Ask and the release summary, which read the reference project only."""
    return SHOWN.get()[0] == PROJECT


def can_draft() -> bool:
    """Whether the page may offer drafting and review."""
    return SHOWN.get()[0] in DRAFTING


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


templates.env.filters["gaps"] = mark_gaps
templates.env.globals.update(badge=lambda s: BADGE.get(s, "default"), label=label, shorten=shorten,
                             href_for=href_for, in_project=in_project, is_reference=is_reference, can_draft=can_draft, ai_approver=ai_approver,
                             app_file=app_file, taproot_url=taproot_url,
                             nav=NAV, more=MORE, nav_current=current, palettes=PALETTES)
