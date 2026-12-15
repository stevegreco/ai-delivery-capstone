"""What every page module shares: the database, the templates and their display helpers."""

import re
from collections.abc import Iterator
from functools import cache
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import Connection, Engine

from delivery_assurance.db import get_engine

PROJECT = "REFERENCE"  # the reviewer view shows the reference dataset (ADR 0002)
HERE = Path(__file__).parent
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
         "SUPPORTED": "success", "PARTIAL": "warning", "UNSUPPORTED": "danger",
         # review decisions (W8-05)
         "APPROVE": "success", "APPROVED": "success", "REJECT": "danger", "REJECTED": "danger",
         "EDIT": "info", "EDITED": "info"}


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
