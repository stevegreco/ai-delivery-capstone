"""W8-15: a run that waits for a person in the database, with a scripted model. No network, no cost.

Each call builds its own engine and shares no object with the one before, as after a restart.
These functions commit, so each test's rows are deleted and its data changes undone afterwards.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from threading import Barrier

import pytest
from sqlalchemy import delete, func, insert, select, text

from delivery_assurance import agent, agent_runs, models
from delivery_assurance.agent import Decision
from delivery_assurance.agent_runs import (APPROVED, EXPIRED, INTERRUPTED, NO_LONGER_ELIGIBLE, WAITING,
                                           AgentPause, AlreadyHandled, StartRefused, can_start, decide_run,
                                           estimate_cost, get_run, list_runs, resume_run, start_run)
from delivery_assurance.db import get_engine
from delivery_assurance.llm import LLMResult, ToolCall, ToolOutput, ToolTurn
from delivery_assurance.llm.usage import LlmCall, record
from delivery_assurance.mock_runner import AgentApproval, AgentExecution, AgentRun, RunnerError
from delivery_assurance.readiness import assess

RUN = {"test_case_id": "TC-0058", "environment": "QA", "build_id": "build-2127"}    # recorded as a FAIL
NEWEST = {**RUN, "build_id": "build-2213"}
SUMMARY = "TC-0058 ran in QA on build-2127 and the outcome was FAIL. This mock run replays EX-00173."
THOUGHT = [{"type": "thinking", "thinking": "zebra first", "signature": "sig", "a": 1}]
YES, NO = Decision(True, "Test Fixture"), Decision(False, "Test Fixture", "not now")


def turn(*calls, text="", stop=None):
    result = LLMResult(text, "fake", stop or ("tool_use" if calls else "end_turn"), 0, 0, 0, 0, 0,
                       Decimal("0.001"), "p", "h", 0)
    return ToolTurn(result, tuple(ToolCall(f"c{i}", n, a) for i, (n, a) in enumerate(calls)), THOUGHT)


TRACE = turn(("get_requirement_trace", {"requirement_id": "REQ-042"}))
PROPOSE = turn(("run_test_case", {**RUN, "reason": "Latest build."}))
DONE = turn(text=SUMMARY)


class Model:
    """Plays these turns and keeps what it was sent. "RESULT" asks for the execution it was given."""
    def __init__(self, *turns):
        self.turns, self.calls, self.history = list(turns), 0, None

    def __call__(self, version, instructions, history, specs):
        self.calls, self.history = self.calls + 1, list(history)
        nxt = self.turns.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        if nxt == "RESULT":
            return turn(("get_execution_result", {"execution_id": json.loads(history[-1][0].text)["execution_id"]}))
        return nxt


@pytest.fixture(autouse=True)
def clean():
    with get_engine().begin() as conn:
        agent_runs.ensure_table(conn)
        run, call = (conn.execute(select(func.coalesce(func.max(t.id), 0))).scalar_one() for t in (AgentRun, LlmCall))
    yield
    with get_engine().begin() as conn:
        mine = select(AgentApproval.id).where(AgentApproval.agent_run_id > run)
        conn.execute(delete(AgentExecution).where(AgentExecution.approval_id.in_(mine)))
        for table in (AgentApproval, AgentPause):
            conn.execute(delete(table).where(table.agent_run_id > run))
        conn.execute(delete(AgentRun).where(AgentRun.id > run))
        conn.execute(delete(LlmCall).where(LlmCall.id > call))


@contextmanager
def data_change(do: str, undo: str):
    with get_engine().begin() as conn:
        conn.execute(text(do))
    try:
        yield
    finally:
        with get_engine().begin() as conn:
            conn.execute(text(undo))


def new_recorded_run(build: str, day: str):
    return data_change(f"""
        INSERT INTO test_execution (test_case_id, release_id, environment, executed_at, outcome, build_id,
                                    project_id, external_id, source_file_id, source_row, source_payload)
        SELECT test_case_id, release_id, environment, '{day}', 'PASS', '{build}', project_id, 'EX-NEW',
               source_file_id, source_row, source_payload
        FROM test_execution WHERE external_id = 'EX-00173'""",
        "DELETE FROM test_execution WHERE external_id = 'EX-NEW'")


def waiting(*before, proposal=PROPOSE):
    run = start_run("REQ-042", turn_fn=Model(*before, proposal))
    assert run.state == WAITING
    return run


def read(run_id):
    with get_engine().connect() as conn:
        return get_run(conn, run_id)


def count(table, run):
    query = select(func.count()).select_from(table)
    if table is AgentExecution:
        query = query.join(AgentApproval)
    with get_engine().connect() as conn:
        return conn.execute(query.where(AgentApproval.agent_run_id == run.id)).scalar_one()


def test_a_run_pauses_and_finishes_after_a_restart():
    run = waiting(TRACE)
    assert run.proposal.arguments == RUN and run.proposal.reason == "Latest build." and run.proposal.test_title
    assert run.version == 1 and (run.expires_at - run.started_at).total_seconds() == pytest.approx(86400, abs=60)
    assert run.decision is None and run.result is None and count(AgentExecution, run) == 0

    approved = decide_run(run.id, Decision(True, " Test Fixture ", "go"), version=run.version)
    assert approved.state == APPROVED and approved.finished_at is None
    assert (approved.decision.decided_by, approved.decision.note) == ("Test Fixture", "go")

    model = Model("RESULT", DONE)
    done = resume_run(run.id, turn_fn=model)
    assert done.state == agent.COMPLETE and done.summary == SUMMARY and done.finished_at
    assert done.result["outcome"] == "FAIL" and done.result["replay_of"] == "EX-00173"
    assert [s["tool"] for s in done.steps] == ["get_requirement_trace", "run_test_case", "get_execution_result"]
    # The model gets the whole conversation back, its own turns unchanged.
    assert model.history[0].startswith("Requirement: REQ-042") and model.history[1] == TRACE
    assert model.history[3] == PROPOSE and json.dumps(model.history[3].provider_content) == json.dumps(THOUGHT)


def test_other_calls_in_the_paused_turn_are_answered_too():
    both = turn(("get_test_case", {"test_case_id": "TC-0058"}), ("run_test_case", {**RUN, "reason": ""}),
                ("get_test_case", {"test_case_id": "TC-0058"}))
    run = waiting(proposal=both)
    decide_run(run.id, YES, version=1)
    model = Model(turn(text="Stopping."))
    resume_run(run.id, turn_fn=model)
    assert [o.call_id for o in model.history[-1]] == ["c0", "c1", "c2"]


def test_history_survives_being_saved():
    history = ["go", PROPOSE, [ToolOutput("c0", "no", is_error=True)]]
    assert agent_runs.history_from_json(json.loads(json.dumps(agent_runs.history_to_json(history)))) == history


def test_two_clicks_use_one_approval():
    run, gate = waiting(), Barrier(2)

    def click(_):
        gate.wait()
        try:
            return decide_run(run.id, YES, version=1).state
        except AlreadyHandled:
            return "REFUSED"
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(click, range(2))) == [APPROVED, "REFUSED"]
    assert count(AgentApproval, run) == count(AgentExecution, run) == 1


def test_a_run_resumes_once():
    run = waiting()
    with pytest.raises(AlreadyHandled):
        resume_run(run.id, turn_fn=Model())      # not approved
    decide_run(run.id, YES, version=1)
    resume_run(run.id, turn_fn=Model("RESULT", DONE))
    again = Model("RESULT", DONE)
    with pytest.raises(AlreadyHandled):
        resume_run(run.id, turn_fn=again)
    assert again.calls == 0


def test_a_rejection_ends_the_run():
    run = waiting()
    over = decide_run(run.id, NO, version=1)
    assert over.state == agent.REJECTED and "not now" in over.detail and over.finished_at
    assert not over.decision.approved and count(AgentExecution, run) == 0
    with pytest.raises(AlreadyHandled):
        decide_run(run.id, YES, version=1)
    with pytest.raises(AlreadyHandled):
        resume_run(run.id, turn_fn=Model())


def test_an_expired_run_cannot_be_approved():
    run = waiting()
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE agent_pause SET expires_at = now() - interval '1 minute' WHERE agent_run_id = :id"),
                     {"id": run.id})
    assert read(run.id).state == EXPIRED and "24 hours" in read(run.id).detail    # before anything marks it
    with get_engine().connect() as conn:
        assert can_start(conn, "REQ-042").ok
    assert decide_run(run.id, YES, version=1).state == EXPIRED
    with get_engine().connect() as conn:
        assert conn.execute(select(AgentRun.state).where(AgentRun.id == run.id)).scalar_one() == EXPIRED
    assert count(AgentApproval, run) == 0


@pytest.mark.parametrize("build, day, warning", [
    ("build-9999", "2099-01-01", "Not the newest run"),
    ("build-2127", "2099-01-01", "New since the proposal")])      # same build: the replay would change
def test_a_newer_run_asks_for_a_fresh_decision(build, day, warning):
    run = waiting()
    with new_recorded_run(build, day):
        asked = decide_run(run.id, YES, version=run.version)
        assert asked.state == WAITING and asked.version == 2 and count(AgentApproval, run) == 0
        assert any(warning in w for w in asked.proposal.warnings) and "EX-NEW" in str(asked.proposal.warnings)
        assert "PASS" not in str(asked.proposal.warnings)
        # A tab still showing the first version can't approve what it didn't show.
        assert decide_run(run.id, YES, version=run.version).state == WAITING
        assert count(AgentApproval, run) == 0
        assert decide_run(run.id, YES, version=2).state == APPROVED


def test_a_test_that_became_ineligible_stops_the_run():
    run = waiting()
    change = ("UPDATE test_case SET status = '{}' WHERE external_id = 'TC-0058' "
              "AND project_id = (SELECT id FROM project WHERE key = 'REFERENCE')")
    with data_change(change.format("NEEDS_REVIEW"), change.format("ACTIVE")):
        over = decide_run(run.id, YES, version=1)
    assert over.state == NO_LONGER_ELIGIBLE and "NEEDS_REVIEW" in over.detail and over.finished_at
    assert count(AgentApproval, run) == 0


def test_a_changed_prompt_ends_a_waiting_run(monkeypatch):
    run = waiting()
    monkeypatch.setattr(agent, "PROMPT_VERSION", "test-execution-agent@next")
    over = decide_run(run.id, YES, version=1)
    assert over.state == EXPIRED and "updated" in over.detail and count(AgentApproval, run) == 0


def test_a_model_failure_after_approval_is_recorded_and_final():
    run = waiting()
    decide_run(run.id, YES, version=1)
    failed = resume_run(run.id, turn_fn=Model(ConnectionError("secret detail")))
    assert failed.state == agent.FAILED and "ConnectionError" in failed.detail and "secret" not in failed.detail
    assert failed.result["outcome"] == "FAIL" and failed.summary is None    # it did run, and says so
    with pytest.raises(AlreadyHandled):
        resume_run(run.id, turn_fn=Model("RESULT", DONE))
    with pytest.raises(AlreadyHandled):
        decide_run(run.id, YES, version=1)
    assert count(AgentApproval, run) == count(AgentExecution, run) == 1


def test_a_model_failure_before_the_proposal_is_recorded():
    run = start_run("REQ-042", turn_fn=Model(TRACE, ConnectionError()))
    assert run.state == agent.FAILED and "nothing ran" in run.detail and len(run.steps) == 1
    assert run.proposal is None and run.version is None


def test_the_command_line_still_sees_the_provider_error():
    with pytest.raises(ConnectionError):
        agent.run_agent("REQ-042", lambda p: YES, turn_fn=Model(ConnectionError()))
    with get_engine().connect() as conn:
        assert list_runs(conn, limit=1)[0].state == agent.FAILED


def test_the_turn_limit_counts_turns_before_the_pause():
    run = waiting(*[TRACE] * (agent.MAX_TURNS - 2))
    decide_run(run.id, YES, version=1)
    model = Model("RESULT", DONE)
    over = resume_run(run.id, turn_fn=model)
    assert over.state == agent.LIMIT_REACHED and model.calls == 1


def test_the_other_stops_still_apply_after_the_pause():
    second = turn(("run_test_case", {**NEWEST, "reason": ""}))
    run = waiting()
    decide_run(run.id, YES, version=1)
    over = resume_run(run.id, turn_fn=Model(second))
    assert over.state == agent.LIMIT_REACHED and over.proposal.arguments == RUN and count(AgentExecution, run) == 1

    run = waiting()
    decide_run(run.id, YES, version=1)
    over = resume_run(run.id, turn_fn=Model("RESULT", turn(text=SUMMARY + " Ready to release.")))
    assert over.state == agent.COMPLETE and over.summary is None and over.problems
    assert "withheld" not in over.detail


def test_one_request_is_never_paid_for_twice():
    run, model = waiting(), Model()
    with pytest.raises(StartRefused, match="waiting for approval") as refused:
        start_run("REQ-042", turn_fn=model)
    assert refused.value.check.active_run_id == run.id and model.calls == 0
    decide_run(run.id, YES, version=1)
    with pytest.raises(StartRefused, match="approved"):
        start_run("REQ-042", turn_fn=model)

    def during(*args):
        with pytest.raises(StartRefused, match="still working"):
            start_run("REQ-042", turn_fn=model)
        return DONE
    resume_run(run.id, turn_fn=during)
    with get_engine().connect() as conn:
        assert can_start(conn, "REQ-042").ok


def test_a_start_sent_again_after_the_run_ended_is_refused():
    with get_engine().connect() as conn:
        seen = can_start(conn, "REQ-042").latest_run_id
    run = start_run("REQ-042", last_seen=seen, turn_fn=Model(ConnectionError()))
    assert run.state == agent.FAILED
    with pytest.raises(StartRefused, match="newer run") as refused:
        start_run("REQ-042", last_seen=seen, turn_fn=Model())
    assert refused.value.check.active_run_id == run.id


def test_two_starts_at_once_make_one_run():
    gate = Barrier(2)

    def click(_):
        gate.wait()
        try:
            return start_run("REQ-042", turn_fn=Model(PROPOSE)).state
        except StartRefused:
            return "REFUSED"
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(click, range(2))) == ["REFUSED", WAITING]


def test_a_run_whose_process_died_reads_as_interrupted_and_blocks_nothing():
    with get_engine().begin() as conn:
        dead = conn.execute(insert(AgentRun).values(
            project="REFERENCE", requirement="REQ-042", environment="QA", prompt_version="p",
            state=agent.RUNNING).returning(AgentRun.id)).scalar_one()
    assert read(dead).state == INTERRUPTED and read(dead).detail
    with get_engine().connect() as conn:
        assert can_start(conn, "REQ-042").ok


@pytest.mark.parametrize("requirement, project, why", [
    ("REQ-065", "REFERENCE", "no test is linked"), ("REQ-034", "REFERENCE", "recorded QA run"),
    ("REQ-999", "REFERENCE", "no requirement"), ("REQ-042", "OTHER", "reference project only")])
def test_a_request_that_cannot_start_says_why_and_records_nothing(requirement, project, why):
    with get_engine().connect() as conn:
        check = can_start(conn, requirement, project=project)
        before = conn.execute(select(func.count()).select_from(AgentRun)).scalar_one()
    assert not check.ok and why in check.reason
    with pytest.raises(StartRefused, match=why):
        start_run(requirement, project=project, turn_fn=Model())
    with get_engine().connect() as conn:
        assert conn.execute(select(func.count()).select_from(AgentRun)).scalar_one() == before


def test_a_decision_needs_a_name_and_a_run():
    run = waiting()
    with pytest.raises(RunnerError, match="name"):
        decide_run(run.id, Decision(True, "  "), version=1)
    with pytest.raises(RunnerError, match="no agent run"):
        decide_run(0, YES, version=1)
    assert read(run.id).state == WAITING and read(0) is None


def test_waiting_runs_are_listed_first():
    run = waiting()
    agent.run_agent("REQ-015", lambda p: NO, turn_fn=Model(turn(("run_test_case", {
        "test_case_id": "TC-0021", "environment": "QA", "build_id": "build-2265", "reason": ""}))))
    with get_engine().connect() as conn:
        first, second = list_runs(conn, limit=2)
        assert agent_runs.count_waiting(conn) == 1
    assert first.id == run.id and second.state == agent.REJECTED
    assert any("newest" in w for w in second.proposal.warnings)      # kept for command line runs too


def test_cost_adds_up_across_the_pause_and_feeds_the_estimate(monkeypatch):
    monkeypatch.setattr(agent, "model_for", lambda _: "test-model")
    monkeypatch.setattr(agent_runs, "model_for", lambda _: "test-model")

    def logging(model):
        def play(*args):
            with get_engine().begin() as conn:
                record(conn, provider="fake", model="test-model", prompt_version=args[0], prompt_hash="h",
                       input_tokens=0, output_tokens=0, cache_read_tokens=0, cache_write_tokens=0,
                       latency_ms=0, cost_usd=Decimal("0.001"))
            return model(*args)
        return play
    with get_engine().connect() as conn:
        assert estimate_cost(conn) is None
    run = start_run("REQ-042", turn_fn=logging(Model(TRACE, PROPOSE)))
    assert run.cost_usd == pytest.approx(0.002)
    decide_run(run.id, YES, version=1)
    assert resume_run(run.id, turn_fn=logging(Model("RESULT", DONE))).cost_usd == pytest.approx(0.004)
    with get_engine().connect() as conn:
        estimate = estimate_cost(conn)
    assert (estimate.runs, estimate.average_usd) == (1, pytest.approx(0.004))


def test_waiting_runs_survive_a_data_reload():
    """rebuild-db drops everything in models.Base; saved runs must not be in it."""
    assert "agent_pause" not in models.Base.metadata.tables


def test_a_mock_result_from_the_app_changes_no_readiness_decision():
    def decisions():
        with get_engine().connect() as conn:
            return {rel: assess(conn, rel) for rel in ("R26.10", "R27.01")}
    before = decisions()
    run = waiting()
    decide_run(run.id, YES, version=1)
    assert decisions() == before
    resume_run(run.id, turn_fn=Model("RESULT", DONE))
    assert decisions() == before
