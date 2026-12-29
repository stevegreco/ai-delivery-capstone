"""Agent runs that wait for a person in the database (W8-15, ADR 0013 D6 as amended).

    start_run      paid   run the agent until it proposes a test, then save the run and stop
    decide_run     free   approve or reject the saved proposal; approving also replays the run
    resume_run     paid   let the agent read the result and explain it
    list_runs, get_run, can_start, estimate_cost     free, for a page

The loop, the checks and the gate are agent.py's; the command line uses the same ones. What is
added here is saving, and checking again: a day can pass between a proposal and its approval.

  - An approval, the checks before it and the mock run it allows are one transaction on a locked
    row. So two clicks can't both count, and an approval is never left unused.
  - An approval names the version of the proposal the person saw. If the test has runs or
    warnings that proposal didn't show, nothing runs and the person is asked again.
  - A run waits for WAIT_HOURS, then it can only expire.
"""

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, Connection, DateTime, Engine, ForeignKey, Numeric, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance import agent
from delivery_assurance.agent import Decision, Paused, Proposal, Session
from delivery_assurance.db import get_engine
from delivery_assurance.llm import (History, LLMResult, ToolCall, ToolOutput, ToolTurn, model_for,
                                    trace)
from delivery_assurance.llm.usage import UsageBase, ensure_table
from delivery_assurance.mock_runner import (AgentApproval, AgentExecution, AgentRun, MockRunner, RunnerError,
                                            execution_id, load_contract)
from delivery_assurance.traceability import run_sql

WAIT_HOURS = 24
PROJECT = "REFERENCE"       # the only project the agent works on

WAITING = "WAITING_FOR_APPROVAL"            # saved; a person must approve or reject
APPROVED = "APPROVED"                       # the mock run is done; the agent hasn't explained it yet
EXPIRED = "EXPIRED"                         # nobody decided in time, or the agent changed meanwhile
NO_LONGER_ELIGIBLE = "NO_LONGER_ELIGIBLE"   # the test could run when proposed, but not when approved
INTERRUPTED = "INTERRUPTED"                 # its process died. Worked out when read, never stored
ACTIVE = (WAITING, APPROVED, agent.RUNNING)     # each blocks a new run for the same request

WHY = {EXPIRED: f"nobody decided within {WAIT_HOURS} hours, so nothing ran",
       INTERRUPTED: "the program stopped before the run finished"}


class AgentPause(UsageBase):
    """What a waiting run needs to go on after a restart. The proposal itself is the run's last step."""
    __tablename__ = "agent_pause"
    agent_run_id: Mapped[int] = mapped_column(ForeignKey("agent_run.id"), primary_key=True)
    paused_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(server_default="1")    # goes up when the warnings change
    # JSON, not JSONB: JSONB reorders keys, and the model's turns must go back as they came.
    history: Mapped[list] = mapped_column(JSON)
    turns: Mapped[int]                                          # model turns used
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))   # spent so far
    options: Mapped[dict] = mapped_column(JSONB)                # the model and its settings
    seen_runs: Mapped[list] = mapped_column(JSONB)              # EX- IDs that existed when last shown


class StartRefused(RunnerError):
    """Nothing was started or paid. check says why, and which run is in the way, if one is."""
    def __init__(self, check: "StartCheck"):
        super().__init__(check.reason)
        self.check = check


class AlreadyHandled(RunnerError):
    """The run isn't at this step any more, for example after a second click. Nothing changed."""


class StartedElsewhere(AlreadyHandled):
    """The user's own assistant started the run over MCP (W8-18), so no paid model may finish it. The
    run stays APPROVED with its result, and the assistant can still explain it."""


@dataclass(frozen=True)
class StartCheck:
    ok: bool
    reason: str = ""                    # why not
    active_run_id: int | None = None    # the waiting, approved or running run in the way
    eligible_tests: int = 0
    latest_run_id: int = 0              # for this request, whatever its state; send it back to start_run


@dataclass(frozen=True)
class CostEstimate:
    """What finished runs with today's model and prompt cost."""
    average_usd: float
    highest_usd: float
    runs: int
    model: str


@dataclass(frozen=True)
class RecordedDecision:
    approved: bool
    decided_by: str
    note: str
    recorded_at: datetime


@dataclass(frozen=True)
class SavedRun:
    id: int
    project: str
    requirement: str
    title: str | None                   # the requirement's, if it is still in the data
    environment: str
    state: str
    detail: str                         # why it is in this state, written by code
    started_at: datetime
    finished_at: datetime | None
    expires_at: datetime | None         # None: it never waited in the database
    model: str | None                   # None: stopped before any model call
    steps: list[dict]                   # [{tool, arguments, reason, ok, result}]
    proposal: Proposal | None
    version: int | None                 # of the proposal; send it back with the decision
    decision: RecordedDecision | None
    result: dict | None                 # as get_execution_result returns it
    summary: str | None                 # the model's text; None when there is none or it was withheld
    problems: list[str]                 # why the summary was withheld
    cost_usd: float | None              # None: a call's price isn't known


# --- Saving the conversation, in the project's own types --------------------------------

def history_to_json(history: History) -> list:
    def item(x):
        if isinstance(x, str):
            return {"user": x}
        if isinstance(x, ToolTurn):
            cost = x.result.cost_usd
            return {"turn": {"result": {**asdict(x.result), "cost_usd": None if cost is None else str(cost)},
                             "calls": [asdict(c) for c in x.calls], "provider_content": x.provider_content}}
        return {"outputs": [asdict(o) for o in x]}
    return [item(x) for x in history]


def history_from_json(saved: list) -> History:
    def item(x):
        if "user" in x:
            return x["user"]
        if "outputs" in x:
            return [ToolOutput(**o) for o in x["outputs"]]
        turn, cost = x["turn"], x["turn"]["result"]["cost_usd"]
        return ToolTurn(LLMResult(**{**turn["result"], "cost_usd": None if cost is None else Decimal(cost)}),
                        tuple(ToolCall(**c) for c in turn["calls"]), turn["provider_content"])
    return [item(x) for x in saved]


# --- Start ------------------------------------------------------------------------------

def can_start(conn: Connection, requirement: str, *, environment: str = "QA",
              project: str = PROJECT) -> StartCheck:
    """Free: whether start_run would call the model for this requirement, and if not, why not."""
    ensure_table(conn)
    if project != PROJECT:
        return StartCheck(False, "the test agent works on the reference project only")
    try:
        tests = MockRunner(conn, requirement, environment, project).get_requirement_trace(requirement)["tests"]
    except RunnerError as e:
        return StartCheck(False, str(e))
    eligible = sum(t["eligible"] for t in tests)
    past = conn.execute(select(AgentRun.id, AgentRun.state).where(
        AgentRun.project == project, AgentRun.requirement == requirement,
        AgentRun.environment == environment).order_by(AgentRun.id.desc())).all()
    latest = past[0].id if past else 0
    # Any number of old rows can say RUNNING after a crash, so the states are read, not trusted.
    for run_id in (r.id for r in past if r.state in ACTIVE):
        if (run := get_run(conn, run_id, project=project)).state in ACTIVE:
            doing = {WAITING: "is waiting for approval", APPROVED: "is approved and not finished",
                     agent.RUNNING: "is still working"}[run.state]
            return StartCheck(False, f"run {run.id} for {requirement} in {environment} {doing}", run.id, eligible, latest)
    stop = agent.cannot_start(tests, requirement, environment)
    return StartCheck(stop is None, stop.detail if stop else "", None, eligible, latest)


def start_run(requirement: str, *, environment: str = "QA", project: str = PROJECT,
              last_seen: int | None = None, llm_options: dict | None = None, turn_fn: Callable[..., ToolTurn] | None = None,
              engine: Engine | None = None) -> SavedRun:
    """Paid. Returns the run WAITING with a proposal, or finished if the agent never made one.
    Raises StartRefused, before anything is recorded or paid, when can_start says no.
    last_seen is the StartCheck.latest_run_id the person was shown: a form sent a second time,
    after the first run ended, is refused too."""
    engine = engine or get_engine()
    options, live = agent.live_turn(llm_options)
    with engine.begin() as conn:
        ensure_table(conn)

    with trace("test-execution-agent") as trace_id:
        def claim(conn: Connection) -> int:
            # Two starts for the same request take turns, so the second one sees the first.
            conn.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(
                f"agent-start/{project}/{requirement}/{environment}", 0))))
            expire_overdue(conn)
            check = can_start(conn, requirement, environment=environment, project=project)
            if check.ok and last_seen not in (None, check.latest_run_id):
                check = replace(check, ok=False, active_run_id=check.latest_run_id or None, reason=(
                    f"there is a newer run for {requirement} in {environment} than the page showed"))
            if not check.ok:
                raise StartRefused(check)
            return agent.create_run(conn, requirement, environment, project, trace_id)

        with agent.working(engine, claim) as run_id:
            session = Session(run_id, requirement, None, environment=environment, project=project,
                              engine=engine, model=options["model"])
            try:
                agent.run_to_stop(session, turn_fn or live)
            except Paused:
                save_pause(session, options)
    with engine.connect() as conn:
        return get_run(conn, run_id, project=project)


def save_pause(session: Session, options: dict) -> None:
    arguments = session.steps[-1]["arguments"]
    with session.engine.begin() as conn:
        conn.execute(insert(AgentPause).values(
            agent_run_id=session.run_id, expires_at=func.now() + text(f"interval '{WAIT_HOURS} hours'"),
            history=history_to_json(session.history), turns=session.turns, cost_usd=session.cost_usd,
            options=options, seen_runs=[r["id"] for r in recorded_runs(conn, session.project, arguments)]))
        conn.execute(update(AgentRun).where(AgentRun.id == session.run_id).values(
            state=WAITING, steps=session.steps))


def recorded_runs(conn: Connection, project: str, arguments: dict) -> list[dict]:
    """Every recorded run of the proposed test in this environment. No outcomes: the approver
    isn't shown them either."""
    return [dict(r) for r in conn.execute(text("""
        SELECT e.external_id AS id, e.build_id, e.executed_at::date AS day
        FROM test_execution e JOIN test_case t ON t.id = e.test_case_id
        JOIN project p ON p.id = t.project_id AND p.key = :project
        WHERE t.external_id = :test AND e.environment = :environment
        ORDER BY e.executed_at DESC NULLS LAST, e.external_id DESC"""),
        {"project": project, "test": arguments["test_case_id"],
         "environment": arguments["environment"]}).mappings()]


# --- Decide -----------------------------------------------------------------------------

def expire_overdue(conn: Connection) -> None:
    conn.execute(update(AgentRun).where(
        AgentRun.id == AgentPause.agent_run_id, AgentRun.state == WAITING,
        AgentPause.expires_at <= func.clock_timestamp()).values(
            state=EXPIRED, detail=WHY[EXPIRED], finished_at=AgentPause.expires_at))


def decide_run(run_id: int, decision: Decision, *, version: int, engine: Engine | None = None) -> SavedRun:
    """Free. version is the SavedRun.version the person was looking at. The returned state says
    what happened:
      APPROVED              the approval is recorded and used; call resume_run
      REJECTED              recorded, and the run is over
      WAITING_FOR_APPROVAL  nothing ran: the proposal changed; show it and ask again
      EXPIRED, NO_LONGER_ELIGIBLE   nothing ran and the run is over; detail says why
    Raises AlreadyHandled if someone already decided, RunnerError for an unknown run or no name."""
    decision = Decision(decision.approved, decision.decided_by.strip(), decision.note.strip())
    if not decision.decided_by:
        raise RunnerError("a decision needs the name of the person who made it")
    with (engine or get_engine()).begin() as conn:
        ensure_table(conn)
        expire_overdue(conn)
        # FOR UPDATE: of two clicks, the second waits here and then finds the run decided.
        run = conn.execute(select(AgentRun).where(AgentRun.id == run_id).with_for_update()).mappings().first()
        if run is None:
            raise RunnerError(f"no agent run {run_id}")
        if run["state"] not in (WAITING, EXPIRED):
            raise AlreadyHandled(f"run {run_id} isn't waiting for a decision")
        if run["state"] == WAITING:
            settle(conn, run, decision, version)
        return get_run(conn, run_id, project=run["project"])


def settle(conn: Connection, run, decision: Decision, version: int) -> None:
    """Apply one decision to a waiting run. The caller holds the run's row lock."""
    pause = conn.execute(select(AgentPause).where(AgentPause.agent_run_id == run["id"])).mappings().one()
    steps = run["steps"]
    step, tool = steps[-1], load_contract()[steps[-1]["tool"]]
    if not decision.approved:
        agent.record_decision(conn, run["id"], proposal_of(steps), decision)
        return agent.finish(conn, run["id"], agent.REJECTED, agent.rejection(decision))
    if run["prompt_version"] != agent.PROMPT_VERSION:
        return agent.finish(conn, run["id"], EXPIRED, "the agent was updated while this run waited, so "
                                                      "nothing ran; start a new run")
    runner = MockRunner(conn, run["requirement"], run["environment"], run["project"])
    try:
        now = agent.propose(conn, runner, tool, step["arguments"], step["reason"])
    except RunnerError as e:
        return agent.finish(conn, run["id"], NO_LONGER_ELIGIBLE, f"nothing ran: since the proposal, {e}")
    recorded = recorded_runs(conn, run["project"], step["arguments"])
    new = [f"New since the proposal: {step['arguments']['test_case_id']} ran in {run['environment']} on "
           f"{r['build_id'] or 'an unnamed build'}, {r['day'] or 'no date'} ({r['id']})"
           for r in recorded if r["id"] not in pause["seen_runs"]]
    if new or set(now.warnings) - set(step["warnings"]):
        step["warnings"] = [*now.warnings, *new]
        conn.execute(update(AgentPause).where(AgentPause.agent_run_id == run["id"]).values(
            version=pause["version"] + 1, seen_runs=[r["id"] for r in recorded]))
        conn.execute(update(AgentRun).where(AgentRun.id == run["id"]).values(steps=steps))
        return None
    if version != pause["version"]:     # changed in another tab: this person hasn't seen it
        return None
    approval_id = agent.record_decision(conn, run["id"], proposal_of(steps), decision)
    result = getattr(runner, tool.name)(**step["arguments"], approval_id=approval_id)
    step.update(ok=True, result=result)
    history = history_from_json(pause["history"])
    turn, outputs = history[-2:]
    outputs.append(ToolOutput(turn.calls[len(outputs)].id, json.dumps(result)))
    conn.execute(update(AgentPause).where(AgentPause.agent_run_id == run["id"]).values(
        history=history_to_json(history)))
    conn.execute(update(AgentRun).where(AgentRun.id == run["id"]).values(state=APPROVED, steps=steps))


# --- Resume -----------------------------------------------------------------------------

def resume_run(run_id: int, *, turn_fn: Callable[..., ToolTurn] | None = None,
               engine: Engine | None = None) -> SavedRun:
    """Paid. Continue an APPROVED run to its end. It runs no test: decide_run did that. Works once:
    if the model fails, the run ends FAILED and keeps its result, and there is nothing to reuse.
    Raises AlreadyHandled unless the run is APPROVED."""
    engine = engine or get_engine()
    with engine.begin() as conn:
        ensure_table(conn)
        options = conn.execute(select(AgentPause.options).where(AgentPause.agent_run_id == run_id)).scalar()
    if turn_fn is None and (options or {}).get("started_by"):
        raise StartedElsewhere(f"run {run_id} was started by the user's own assistant, which explains it")

    def claim(conn: Connection) -> int:
        claimed = conn.execute(update(AgentRun).where(AgentRun.id == run_id, AgentRun.state == APPROVED)
                               .values(state=agent.RUNNING).returning(AgentRun.id)).scalar()
        if claimed is None:
            raise AlreadyHandled(f"run {run_id} isn't approved and waiting to continue")
        return claimed

    with agent.working(engine, claim):
        with engine.connect() as conn:
            run = conn.execute(select(AgentRun).where(AgentRun.id == run_id)).mappings().one()
            pause = conn.execute(select(AgentPause).where(AgentPause.agent_run_id == run_id)).mappings().one()
        session = Session(run_id, run["requirement"], None, environment=run["environment"],
                          project=run["project"], engine=engine, model=pause["options"]["model"])
        session.history, session.steps = history_from_json(pause["history"]), run["steps"]
        session.turns, session.cost_usd = pause["turns"], float(pause["cost_usd"])
        session.executed = run["steps"][-1]["result"]["execution_id"]
        _, live = agent.live_turn(pause["options"])
        with trace("test-execution-agent", run["trace_id"]):
            agent.run_to_stop(session, turn_fn or live)
    with engine.connect() as conn:
        return get_run(conn, run_id, project=run["project"])


# --- Read -------------------------------------------------------------------------------

def proposal_of(steps: list[dict]) -> Proposal | None:
    """The run a person was asked about. A refused call was never shown to anyone, and a second
    one ends the loop, so it is the first that wasn't refused."""
    for s in steps:
        if s["tool"] == "run_test_case" and "refused" not in (s["result"] or {}):
            return Proposal(s["tool"], load_contract()[s["tool"]].risk, s["arguments"], s["reason"],
                            s.get("test_title", ""), tuple(s.get("warnings", ())))
    return None


def list_runs(conn: Connection, *, project: str = PROJECT, limit: int = 50) -> list[SavedRun]:
    """Runs from the app and the command line, those waiting for a person first, then the newest."""
    return read_runs(conn, project, None, limit)


def get_run(conn: Connection, run_id: int, *, project: str = PROJECT) -> SavedRun | None:
    return next(iter(read_runs(conn, project, run_id, 1)), None)


def count_waiting(conn: Connection, *, project: str = PROJECT) -> int:
    ensure_table(conn)
    return conn.execute(select(func.count()).select_from(AgentRun).join(AgentPause).where(
        AgentRun.project == project, AgentRun.state == WAITING,
        AgentPause.expires_at > func.clock_timestamp())).scalar_one()


def read_runs(conn: Connection, project: str, run_id: int | None, limit: int) -> list[SavedRun]:
    ensure_table(conn)
    rows = run_sql(conn, "agent/runs", project=project, run_id=run_id, limit=limit, run_lock=agent.RUN_LOCK)
    approvals = {a["agent_run_id"]: a for a in conn.execute(
        select(AgentApproval.__table__, AgentExecution.id.label("execution"))
        .outerjoin(AgentExecution, AgentExecution.approval_id == AgentApproval.id)
        .where(AgentApproval.agent_run_id.in_([r["id"] for r in rows]))
        .order_by(AgentApproval.id)).mappings()}
    return [saved_run(conn, r, approvals.get(r["id"])) for r in rows]


def saved_run(conn: Connection, r: dict, a) -> SavedRun:
    state, steps = r["state_now"], r["steps"] or []
    result = MockRunner(conn, r["requirement"], r["environment"], r["project"]).get_execution_result(
        execution_id(a["execution"])) if a and a["execution"] else None
    problems = agent.summary_problems(r["summary"], result) if state == agent.COMPLETE else []
    return SavedRun(
        id=r["id"], project=r["project"], requirement=r["requirement"], title=r["title"],
        environment=r["environment"], state=state,
        detail=(r["detail"] or WHY.get(state, "")).split(agent.WITHHELD)[0],
        started_at=r["started_at"],
        finished_at=r["finished_at"] or (r["expires_at"] if state == EXPIRED else None),
        expires_at=r["expires_at"], model=r["model"], steps=steps, proposal=proposal_of(steps),
        version=r["version"],
        decision=RecordedDecision(a["decision"] == "APPROVED", a["decided_by"], a["note"] or "",
                                  a["recorded_at"]) if a else None,
        result=result, summary=r["summary"] if state == agent.COMPLETE and not problems else None,
        problems=problems, cost_usd=None if r["cost_usd"] is None else float(r["cost_usd"]))


def estimate_cost(conn: Connection, *, project: str = PROJECT) -> CostEstimate | None:
    """Free: what a whole run costs, start and resume together, from past runs that completed with
    today's model and prompt. None when there are none to go by."""
    ensure_table(conn)
    model = model_for("test-execution-agent")
    row = conn.execute(text("""
        SELECT avg(cost) AS average, max(cost) AS highest, count(*) AS runs FROM (
            SELECT sum(c.cost_usd) AS cost FROM agent_run r
            JOIN llm_call c ON c.trace_id = r.trace_id AND c.prompt_version = r.prompt_version
            WHERE r.project = :project AND r.state = :complete AND r.model = :model AND r.prompt_version = :prompt
            GROUP BY r.id HAVING bool_and(c.cost_usd IS NOT NULL)) past"""),
        {"project": project, "complete": agent.COMPLETE, "model": model,
         "prompt": agent.PROMPT_VERSION}).mappings().one()
    if not row["runs"]:
        return None
    return CostEstimate(float(row["average"]), float(row["highest"]), row["runs"], model)
