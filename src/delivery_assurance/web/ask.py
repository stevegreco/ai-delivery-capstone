"""Ask: grounded answers (W5-01), in two steps so retrieval is visible on its own.

The Records page is here. The Guided page asks with the same functions, so both give one answer."""

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from sqlalchemy import Connection

from delivery_assurance.grounding import Grounded, build_pack, ground
from delivery_assurance.web import items
from delivery_assurance.web.core import PROJECT, db, engine, page, read_form

router = APIRouter()


@router.get("/ask", response_class=HTMLResponse)
def ask(request: Request, q: str = "", archived: bool = False, conn: Connection = Depends(db)):
    """Step 1, free: the evidence pack the search finds. No model call.

    A GET, so a search can be bookmarked and reloaded at no cost.
    """
    pack = build_pack(conn, q, include_archived=archived) if q.strip() else None
    return page(request, "ask.html", conn, q=q, archived=archived, pack=pack, grounded=None,
                named=items.named_in(conn, q, PROJECT))


@router.post("/ask", response_class=HTMLResponse)
async def ask_answer(request: Request):
    """Step 2, paid: answer from the pack, check citations, judge support (1-2 calls).

    A POST, so reloading the page asks before paying again.
    """
    form = await read_form(request)
    q = form.get("q", "").strip()
    archived = form.get("archived") == "true"
    if not q:
        raise HTTPException(400, "Enter a question.")
    grounded = await run_in_threadpool(answer_question, q, archived)
    with engine().connect() as conn:
        return page(request, "ask.html", conn, q=q, archived=archived, pack=grounded.pack,
                    named=items.named_in(conn, q, PROJECT), grounded=grounded,
                    verdicts={v.claim: v for v in grounded.verdicts}, calls=calls(grounded))


def answer_question(q: str, archived: bool = False) -> Grounded:
    """The same flow as `uv run ground`: pack, answer, check, judge, record."""
    with engine().connect() as conn:
        pack = build_pack(conn, q, include_archived=archived)
    return ground(pack, engine=engine())


def calls(grounded: Grounded) -> list:
    return [c for c in (grounded.answer_call, grounded.judge_call) if c]


def cost_of(grounded: Grounded) -> float | None:
    """What the answer cost. None if a call has no price, never a guess."""
    costs = [c.cost_usd for c in calls(grounded)]
    return None if None in costs else sum(costs)


def query(q: str) -> str:
    return urlencode({"q": q})
