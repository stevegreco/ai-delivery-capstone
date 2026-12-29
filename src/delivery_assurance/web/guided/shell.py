"""What every Guided page shares: its address, its release and its top bar."""

import re
from urllib.parse import quote

from fastapi import Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import Connection

from delivery_assurance.readiness import Readiness
from delivery_assurance.web.core import DRAFTING, PROJECT, engine, known_project, page, release_or_404, templates

PREFIX = "/guided/p/{project}/{release}"
STORY = "/story/p/{project}/{release}"      # the front door (W8-27)
DECISION = {"BLOCKED": ("Blocked", "no"), "REVIEW_REQUIRED": ("Needs review", "wait"),
            "READY_WITH_RISK": ("Ready, with accepted risk", "wait"), "READY": ("Ready", "yes")}
NUMBERS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def address(project: str, release: str, path: str = "") -> str:
    return f"/guided/p/{project}/{quote(release, safe='')}{path}"


def story_address(project: str, release: str, requirement: str = "") -> str:
    path = f"/story/p/{project}/{quote(release, safe='')}"
    return f"{path}/{quote(requirement, safe='')}" if requirement else path


def reference_only(project: str = Depends(known_project)) -> str:
    """For Ask and the test agent, which read the reference project only."""
    if project != PROJECT:
        raise HTTPException(404, "Asking and the test agent work on the Reference project only.")
    return project


def drafting_project(project: str = Depends(known_project)) -> str:
    """For pages that draft or review (W8-21)."""
    if project not in DRAFTING:
        raise HTTPException(404, "AI drafting and review work on the Reference and Demo projects only.")
    return project


def known_release(release: str, project: str = Depends(reference_only)) -> None:
    """For a click that can pay for a model call: an unknown release is a 404 before anything is spent."""
    with engine().connect() as conn:
        release_or_404(conn, release, project)


def show(request: Request, name: str, conn: Connection, release: str, *, records: str,
         result: Readiness | None = None, status: int = 200, **context) -> HTMLResponse:
    """Draw a Guided page. `records` is where the same thing is in the Records view."""
    project = request.state.project.key
    result = result or release_or_404(conn, release, project)
    response = page(request, f"guided/{name}.html", conn, release=release, result=result, records=records,
                    at=address(project, release), story=story_address(project, release), chip=DECISION[result.decision], **context)
    response.status_code = status
    return response


def plain(title: str) -> str:
    """A requirement's title without the data set's "- scenario 4". Its ID is always beside it."""
    return re.sub(r" - scenario \d+$", "", title or "")


def in_words(n: int, start: bool = False) -> str:
    """Small numbers as words, for sentences."""
    word = NUMBERS[n] if 0 <= n < len(NUMBERS) else str(n)
    return word.capitalize() if start else word


def human_day(moment) -> str:
    return f"{moment:%B} {moment.day}" if moment else ""


templates.env.filters.update(plain=plain, words=in_words, human_day=human_day)
