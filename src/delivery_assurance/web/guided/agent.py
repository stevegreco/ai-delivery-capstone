"""The test agent in the Guided view (W8-17). agent_runs.py and the ADR 0013 rules do the work, through
the functions the Records pages use; this only draws one run at a time.
"""

from functools import partial

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import Connection

from delivery_assurance.agent_runs import SavedRun, StartRefused
from delivery_assurance.web import agent_pages as agent
from delivery_assurance.web.core import db, read_form
from delivery_assurance.web.guided.shell import PREFIX, address, known_release, reference_only, show

router = APIRouter(prefix=PREFIX + "/agent")


def start_page(request: Request, release: str, conn: Connection, requirement: str = "", environment: str = "QA",
               refused: StartRefused | None = None) -> HTMLResponse:
    facts = agent.start_facts(conn, requirement, environment)
    return show(request, "agent", conn, release, records="/agent", refused=refused,
                status=409 if refused else 200, **facts)


def run_page(request: Request, release: str, conn: Connection, run: SavedRun, *, refused: str = "",
             form: dict | None = None) -> HTMLResponse:
    response = show(request, "agent_run", conn, release, records=f"/agent/{run.id}",
                    **agent.run_facts(request, conn, run, refused, form))
    return agent.finish(response, run, refused)


@router.get("", response_class=HTMLResponse)
def start_or_pick(request: Request, release: str, requirement: str = "", environment: str = "QA",
                  project: str = Depends(reference_only), conn: Connection = Depends(db)):
    """Free: the run that waits for a person, or whether a new one can start and what it costs."""
    return start_page(request, release, conn, requirement, environment)


@router.post("", response_class=HTMLResponse, dependencies=[Depends(known_release)])
def start(request: Request, release: str, form: dict = Depends(read_form), project: str = Depends(reference_only)):
    return agent.save_start(form, address(project, release, "/agent"), partial(start_page, request, release))


@router.get("/{run_id:int}", response_class=HTMLResponse)
def one_run(request: Request, release: str, run_id: int, project: str = Depends(reference_only),
            conn: Connection = Depends(db)):
    return run_page(request, release, conn, agent.run_or_404(conn, run_id))


@router.post("/{run_id:int}/decide", response_class=HTMLResponse, dependencies=[Depends(known_release)])
def decide(request: Request, release: str, run_id: int, form: dict = Depends(read_form),
           project: str = Depends(reference_only)):
    return agent.save_decision(run_id, form, address(project, release, "/agent"), partial(run_page, request, release))


@router.post("/{run_id:int}/continue", response_class=HTMLResponse, dependencies=[Depends(known_release)])
def go_on(request: Request, release: str, run_id: int, project: str = Depends(reference_only)):
    return agent.save_continue(run_id, address(project, release, "/agent"), partial(run_page, request, release))
