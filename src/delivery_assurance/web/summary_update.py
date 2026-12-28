"""Update a release's AI summary (W8-14): a free confirm page, then one paid run.

readiness_summary.update_summary does the work and makes sure one click can't pay twice.
The reference project only, like every other paid action.
"""

import logging
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection

from delivery_assurance import readiness_summary
from delivery_assurance.readiness import assess
from delivery_assurance.web.core import PROJECT, db, engine, in_project, page, read_form

router = APIRouter(prefix="/summary")
log = logging.getLogger(__name__)


def known(conn: Connection, release: str) -> None:
    try:
        assess(conn, release, PROJECT)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


def confirm_page(request: Request, conn: Connection, release: str, **outcome) -> HTMLResponse:
    return page(request, "summary_update.html", conn, release=release,
                p=readiness_summary.preview_update(conn, release, PROJECT), **outcome)


@router.get("/{release}", response_class=HTMLResponse)
def confirm(request: Request, release: str, conn: Connection = Depends(db)):
    """Free: what the update would explain, with which model, and what it costs."""
    known(conn, release)
    return confirm_page(request, conn, release)


@router.post("/{release}", response_class=HTMLResponse)
def update(request: Request, release: str, form: dict = Depends(read_form), conn: Connection = Depends(db)):
    """Paid. Not async, so it runs in a worker thread and other pages keep answering."""
    known(conn, release)
    try:
        done = readiness_summary.update_summary(release, form.get("seen", ""), project=PROJECT, engine=engine())
    except readiness_summary.UpdateRefused as e:
        response = confirm_page(request, conn, release, refused=str(e))
        response.status_code = 409
        return response
    except readiness_summary.UpdateFailed as e:
        log.exception("updating the summary of %s failed", release)
        response = confirm_page(request, conn, release, failed=str(e))
        response.status_code = 502
        return response
    address = in_project(f"/releases/{quote(release)}", PROJECT)
    return RedirectResponse(f"{address}?updated={done.summary_id}#why", status_code=303)
