"""Golden-match pages (W8-05): does this test really cover the item the golden expects?

The rules and the recalculated result come from golden_match.py. Process:
docs/review-process.md, part B.
"""

from functools import cache

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from delivery_assurance.golden import Scenario, load_scenarios
from delivery_assurance.golden_match import Run, give_verdict, load_runs
from delivery_assurance.review import ReviewError
from delivery_assurance.web.core import (db, page, read_form, remember_reviewer,
                                         remembered_reviewer, reviewer_in, writer)

router = APIRouter(prefix="/review/golden")


@cache
def scenarios() -> dict[str, Scenario]:
    return {s.id: s for s in load_scenarios()}


def result(run: Run, state: str) -> str:
    return "PASS" if state == scenarios()[run.golden].expected_state else "FAIL"


@router.get("", response_class=HTMLResponse)
def golden_runs(request: Request, conn: Connection = Depends(db)):
    """Every scoring run: the LLM's result, and the result after people checked it."""
    return page(request, "golden_runs.html", conn, result=result, scenarios=scenarios(), runs=load_runs(conn))


@router.get("/{call_id}", response_class=HTMLResponse)
def golden_run(request: Request, call_id: int, conn: Connection = Depends(db)):
    return run_page(request, conn, call_id)


@router.post("/{call_id}/{item_no}", response_class=HTMLResponse)
def verdict(request: Request, call_id: int, item_no: int, form: dict = Depends(read_form),
            begin=Depends(writer), conn: Connection = Depends(db)):
    """Record one verdict on one match. Refused: the same page with the reason."""
    item = item_or_404(load_run(conn, call_id), item_no)
    reviewer, test = reviewer_in(form), form.get("test", "")
    try:
        if not reviewer:
            raise ReviewError("enter your name, so the verdict is on record as yours")
        with begin() as tx:
            # Two people at once: the second waits here, then sees the first one's verdict.
            tx.execute(text("SELECT 1 FROM golden_match WHERE id = :id FOR UPDATE"),
                       {"id": item.match["id"]})
            if form.get("seen") != seen(item_or_404(load_run(tx, call_id), item_no)):
                raise ReviewError("someone gave a verdict on this match after you opened the page. "
                                  "Read it before adding yours")
            give_verdict(tx, item.match["id"], form.get("verdict", ""), reviewer,
                         form.get("reason", ""), int(test[1:]) if test[1:].isdecimal() else None)
        response = RedirectResponse(f"/review/golden/{call_id}#item-{item_no}", status_code=303)
    except ReviewError as e:
        response = run_page(request, conn, call_id, refused=str(e), refused_item=item_no, form=form)
        response.status_code = 409
    remember_reviewer(response, reviewer)
    return response


def load_run(conn: Connection, call_id: int) -> Run:
    runs = load_runs(conn, call_id) if 0 < call_id < 2**31 else []
    if not runs:
        raise HTTPException(404, f"no golden scoring run {call_id}")
    return runs[0]


def item_or_404(run: Run, item_no: int):
    for item in run.items:
        if item.match["item_no"] == item_no:
            return item
    raise HTTPException(404, f"{run.golden} has no item {item_no}")


def seen(item) -> str:
    return str(item.verdicts[0]["id"] if item.verdicts else 0)


def run_page(request: Request, conn: Connection, call_id: int, refused: str | None = None,
             refused_item: int | None = None, form: dict | None = None) -> HTMLResponse:
    run, form = load_run(conn, call_id), form or {}
    tests = {t["id"]: t for t in conn.execute(text(
        "SELECT * FROM test_candidate WHERE id = ANY(:ids) ORDER BY id"),
        {"ids": run.test_ids}).mappings()}
    return page(request, "golden_run.html", conn, run=run, scenario=scenarios()[run.golden], tests=tests,
                result=result, seen=seen, refused=refused, refused_item=refused_item, form=form,
                reviewer=form.get("reviewer") or remembered_reviewer(request))
