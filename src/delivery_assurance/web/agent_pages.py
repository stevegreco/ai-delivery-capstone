"""Test agent pages (W8-15): start a run, then approve or reject the test the agent proposes.

The pages decide nothing. What may start, what an approval covers and what is checked again
come from agent_runs.py. The two paid steps are POSTs that redirect, so a reload pays nothing.
They are plain functions, so FastAPI runs them in a thread and the app stays responsive.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection

from delivery_assurance import agent, agent_runs
from delivery_assurance.agent import Decision
from delivery_assurance.agent_runs import AlreadyHandled, SavedRun, StartRefused
from delivery_assurance.web import items
from delivery_assurance.web.core import (PROJECT, db, engine, label, page, read_form, remember_reviewer,
                                         remembered_reviewer, reviewer_in)

router = APIRouter(prefix="/agent")

ENVIRONMENTS = ("QA", "SIT", "UAT")
REFRESH_SECONDS = 3


@dataclass(frozen=True)
class State:
    """How a run's state is shown. Display only."""
    name: str
    badge: str
    ended: str = ""     # what happened, when a run ends without an explained result


STATES = {
    agent.RUNNING: State("Working", "default"),
    agent_runs.WAITING: State("Waiting for you", "warning"),
    agent_runs.APPROVED: State("Not finished", "warning"),
    agent.COMPLETE: State("Finished", "default"),
    agent.REJECTED: State("Rejected", "default", "Nothing ran, and the rejection is on record."),
    agent_runs.EXPIRED: State("Expired", "default", "Nothing ran. A proposal can't be approved after it expires."),
    agent_runs.NO_LONGER_ELIGIBLE: State("Test not allowed", "warning", "The test can no longer be run, so nothing ran."),
    agent_runs.INTERRUPTED: State("Interrupted", "danger", "The app or the command stopped while the agent was working."),
    agent.FAILED: State("AI call failed", "danger", "The AI service didn't answer, so the agent couldn't go on."),
    agent.NO_EVIDENCE: State("No result", "warning", "There is no recorded result to replay, so nothing was shown."),
    agent.NOTHING_TO_RUN: State("No test to run", "default", "No linked test may be run."),
    agent.LIMIT_REACHED: State("Stopped at a limit", "warning", "The agent tried to go past a fixed limit, so code stopped it."),
    agent.INCOMPLETE: State("Stopped early", "warning", "The agent stopped before it finished."),
}


@dataclass(frozen=True)
class Step:
    title: str
    about: str
    dot: str = "ok"         # ok or warn
    returned: str = ""      # exactly what the tool answered
    gate: bool = False      # the proposal a person was asked about


def steps_of(run: SavedRun) -> list[Step]:
    """The agent's recorded steps in plain words. Nothing is added: each one is a stored call."""
    shown, asked = [], False
    for s in run.steps:
        result, tool = s["result"] or {}, s["tool"]
        returned = json.dumps(result, indent=2, ensure_ascii=False) if result else ""
        if "refused" in result:
            shown.append(Step("Code refused a call", f"{tool}: {result['refused']}.", "warn", returned))
        elif tool == "run_test_case" and not asked:
            asked = True
            shown.append(Step("", "", returned=returned, gate=True))
        elif tool == "run_test_case":
            shown.append(Step("Asked for a second run", "Code refused it. One run is allowed for each request.", "warn"))
        elif tool == "get_requirement_trace":
            may = [t for t in result["tests"] if t["eligible"]]
            builds = sum(len(t["builds"]) for t in may)
            shown.append(Step("Read the requirement and its tests",
                              f"Found {counted(len(may), 'test')} it may run, with {counted(builds, 'build')} in "
                              f"{result['environment']}. The agent sees run dates but not results, so it can't "
                              "pick a build that passed.", returned=returned))
        elif tool == "get_test_case":
            shown.append(Step(f"Read test {result['test_case_id']}",
                              f"{label(result['test_type'])} test. {label(result['status'])} and "
                              f"{label(result['automation_status']).lower()}.", returned=returned))
        else:
            shown.append(Step("Read the result", "Code looked it up by the ID of the approved run.", returned=returned))
    return shown


def counted(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")


def last_run(run: SavedRun) -> str | None:
    """The date the proposed build was last run on, as the agent was told."""
    if run.proposal is None:
        return None
    asked = run.proposal.arguments
    return next((b["last_run"] for s in run.steps if s["tool"] == "get_requirement_trace" and s["ok"]
                 for t in s["result"]["tests"] if t["test_case_id"] == asked["test_case_id"]
                 # The first runs, before prompt v2, stored builds without their dates.
                 for b in t["builds"] if isinstance(b, dict) and b["build_id"] == asked["build_id"]), None)


def when(moment: datetime | None) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if moment else "-"


SHOWN = {"states": STATES, "when": when, "WAITING": agent_runs.WAITING, "APPROVED": agent_runs.APPROVED,
         "RUNNING": agent.RUNNING, "COMPLETE": agent.COMPLETE}


def start_facts(conn: Connection, requirement: str, environment: str) -> dict:
    """Free: what both views show before a run starts."""
    requirement = requirement.strip().upper()
    environment = environment if environment in ENVIRONMENTS else ENVIRONMENTS[0]
    runs = agent_runs.list_runs(conn, project=PROJECT)
    return {**SHOWN, "requirement": requirement, "environment": environment, "environments": ENVIRONMENTS,
            "check": agent_runs.can_start(conn, requirement, environment=environment, project=PROJECT)
            if requirement else None,
            "title": items.titles(conn, [requirement], PROJECT).get(requirement),
            "price": agent_runs.estimate_cost(conn, project=PROJECT),
            "waiting": [r for r in runs if r.state == agent_runs.WAITING],
            "others": [r for r in runs if r.state != agent_runs.WAITING]}


def start_page(request: Request, conn: Connection, requirement: str, environment: str,
               refused: StartRefused | None = None) -> HTMLResponse:
    response = page(request, "agent.html", conn, refused=refused, **start_facts(conn, requirement, environment))
    if refused:
        response.status_code = 409
    return response


def run_facts(request: Request, conn: Connection, run: SavedRun, refused: str, form: dict | None) -> dict:
    """What both views show about a run."""
    form = form or {}
    return {**SHOWN, "run": run, "steps": steps_of(run), "last_run": last_run(run),
            "price": agent_runs.estimate_cost(conn, project=PROJECT), "refused": refused,
            "note": form.get("note", ""), "reviewer": reviewer_in(form) or remembered_reviewer(request)}


def run_page(request: Request, conn: Connection, run: SavedRun, *, refused: str = "",
             form: dict | None = None) -> HTMLResponse:
    return finish(page(request, "agent_run.html", conn, **run_facts(request, conn, run, refused, form)), run, refused)


def finish(response: HTMLResponse, run: SavedRun, refused: str) -> HTMLResponse:
    if refused:
        response.status_code = 409
    elif run.state == agent.RUNNING:
        response.headers["Refresh"] = str(REFRESH_SECONDS)      # nothing to fill in on it meanwhile
    return response


def run_or_404(conn: Connection, run_id: int) -> SavedRun:
    run = agent_runs.get_run(conn, run_id, project=PROJECT) if run_id < 2**31 else None
    if run is None:
        raise HTTPException(404, f"There is no agent run {run_id}.")
    return run


@router.get("", response_class=HTMLResponse)
def start_or_pick(request: Request, requirement: str = "", environment: str = "QA",
                  conn: Connection = Depends(db)):
    """Free: whether a run can start and what it costs, the runs waiting for a person, and past runs."""
    return start_page(request, conn, requirement, environment)


@router.post("", response_class=HTMLResponse)
def start(request: Request, form: dict = Depends(read_form)):
    """Paid: the agent works until it proposes a test, then the run waits."""
    return save_start(form, "/agent", partial(start_page, request))


def save_start(form: dict, at: str, start_page: Callable[..., HTMLResponse]) -> HTMLResponse:
    """Start a run for either view: `at` is where its agent pages are, `start_page` draws a refusal."""
    requirement, environment = form.get("requirement", ""), form.get("environment", "")
    try:
        run = agent_runs.start_run(requirement, environment=environment, project=PROJECT,
                                   last_seen=number(form.get("seen")), engine=engine())
    except StartRefused as e:
        with engine().connect() as conn:
            return start_page(conn, requirement, environment, refused=e)
    return RedirectResponse(f"{at}/{run.id}", status_code=303)


@router.get("/{run_id:int}", response_class=HTMLResponse)
def show(request: Request, run_id: int, conn: Connection = Depends(db)):
    return run_page(request, conn, run_or_404(conn, run_id))


@router.post("/{run_id:int}/decide", response_class=HTMLResponse)
def decide(request: Request, run_id: int, form: dict = Depends(read_form)):
    """Record the decision, which is free. After an approval, the agent goes on straight away (paid)."""
    return save_decision(run_id, form, "/agent", partial(run_page, request))


def save_decision(run_id: int, form: dict, at: str, run_page: Callable[..., HTMLResponse]) -> HTMLResponse:
    """One decision, for either view. `run_page` draws the run with why it was refused."""
    reviewer, action = reviewer_in(form), form.get("action")
    refused = ("Enter your name, so the decision is on record as yours." if not reviewer
               else "Choose approve or reject." if action not in ("approve", "reject") else "")
    with engine().connect() as conn:
        run = run_or_404(conn, run_id)
        if refused:
            return run_page(conn, run, refused=refused, form=form)
    try:
        run = agent_runs.decide_run(run_id, Decision(action == "approve", reviewer, form.get("note", "")),
                                    version=number(form.get("version")), engine=engine())
        if run.state == agent_runs.APPROVED:
            agent_runs.resume_run(run_id, engine=engine())
    except AlreadyHandled:
        return already_handled(run_id, run_page)
    response = RedirectResponse(f"{at}/{run_id}", status_code=303)
    remember_reviewer(response, reviewer)
    return response


@router.post("/{run_id:int}/continue", response_class=HTMLResponse)
def go_on(request: Request, run_id: int):
    """Paid: finish an approved run that the app didn't get to continue."""
    return save_continue(run_id, "/agent", partial(run_page, request))


def save_continue(run_id: int, at: str, run_page: Callable[..., HTMLResponse]) -> HTMLResponse:
    with engine().connect() as conn:
        run_or_404(conn, run_id)
    try:
        agent_runs.resume_run(run_id, engine=engine())
    except AlreadyHandled:
        return already_handled(run_id, run_page)
    return RedirectResponse(f"{at}/{run_id}", status_code=303)


def already_handled(run_id: int, run_page: Callable[..., HTMLResponse]) -> HTMLResponse:
    with engine().connect() as conn:
        return run_page(conn, run_or_404(conn, run_id),
                        refused="This was already done, perhaps in another tab. The page shows the run as it is now.")


def number(value: str | None) -> int:
    """A number from a hidden field. Anything else is -1, which never matches."""
    return int(value) if value and value.isascii() and value.isdigit() else -1
