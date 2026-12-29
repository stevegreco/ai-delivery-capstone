"""W8-18: a test run proposed by the user's assistant, approved by a person, explained by the assistant.
No LLM calls: `converse` fails here if anything reaches for it.

agent_runs.py commits on its own, so these tests delete the rows they made: this requirement, started here.
"""

from contextlib import contextmanager

import pytest
from mcp.client import Client
from mcp_kit import APPS, drawn, words
from sqlalchemy import delete, func, select, text

from delivery_assurance import agent, agent_runs
from delivery_assurance.agent_runs import APPROVED, EXPIRED, NO_LONGER_ELIGIBLE, WAITING, AgentPause, can_start, get_run
from delivery_assurance.db import get_engine
from delivery_assurance.llm.usage import LlmCall
from delivery_assurance.mcp_server import core, server, test_runs
from delivery_assurance.mock_runner import AgentApproval, AgentExecution, AgentRun

REQ, TEST, NOT_AUTOMATED = "REQ-077", "TC-0105", "TC-0106"
NEWEST, OLDER = "build-2211", "build-2255"      # the higher number is the older run
CHOICE = {"requirement": REQ, "test": TEST, "build": NEWEST, "reason": "It is the newest QA run."}
pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    def paid(*args, **kwargs):
        raise AssertionError("a model was called")
    monkeypatch.setattr(agent, "converse", paid)
    with get_engine().begin() as conn:
        agent_runs.ensure_table(conn)
        last = conn.execute(select(func.coalesce(func.max(AgentRun.id), 0))).scalar_one()
        calls = conn.execute(select(func.count()).select_from(LlmCall)).scalar_one()
    yield
    with get_engine().begin() as conn:
        mine = list(conn.execute(select(AgentRun.id).where(
            AgentRun.id > last, AgentRun.requirement == REQ, AgentRun.model.like(f"%{test_runs.REPORTED}"))).scalars())
        approvals = select(AgentApproval.id).where(AgentApproval.agent_run_id.in_(mine))
        conn.execute(delete(AgentExecution).where(AgentExecution.approval_id.in_(approvals)))
        for table in (AgentApproval, AgentPause):
            conn.execute(delete(table).where(table.agent_run_id.in_(mine)))
        conn.execute(delete(AgentRun).where(AgentRun.id.in_(mine)))
    # After the cleanup is saved: a failure inside it would undo it and leave these runs behind.
    with get_engine().connect() as conn:
        assert conn.execute(select(func.count()).select_from(LlmCall)).scalar_one() == calls


def saved(run_id: int):
    with get_engine().connect() as conn:
        return get_run(conn, run_id)


def count(table, run_id: int) -> int:
    query = select(func.count()).select_from(table)
    if table is AgentExecution:
        query = query.join(AgentApproval)
    with get_engine().connect() as conn:
        return conn.execute(query.where(AgentApproval.agent_run_id == run_id)).scalar_one()


def id_of(result) -> int:
    assert not result.is_error, words(result)
    return drawn(result)["data"]["run"]["id"]


def say_yes(shown, **changes) -> dict:
    return {"ticket": shown.meta[core.TICKET], "reviewer": "Test Fixture", "action": "approve", **changes}


def good_summary(run) -> str:
    r = run.result
    return (f"{r['test_case_id']} on {r['build_id']} in {r['environment']} has the outcome {r['outcome']}. "
            f"This mock run replays {r['replay_of']}, so nothing was executed again.")


@contextmanager
def data_change(do: str, undo: str):
    with get_engine().begin() as conn:
        conn.execute(text(do))
    try:
        yield
    finally:
        with get_engine().begin() as conn:
            conn.execute(text(undo))


async def test_find_lists_tests_with_dates_and_no_outcomes():
    async with Client(server.build()) as client:
        got = words(await client.call_tool("find_tests_to_run", {"requirement": "req-077", "environment": "qa"}))
        assert f"{TEST} " in got and f"{NEWEST} last run 2026-10-11, {OLDER} last run 2026-10-02" in got
        assert f"{NOT_AUTOMATED} " in got and "CANDIDATE, not AUTOMATED" in got and "propose_test_run" in got
        assert not any(o in got for o in ("PASS", "FAIL", "BLOCKED"))
        for wrong, why in (({"requirement": "REQ-999"}, "No requirement REQ-999"),
                           ({"requirement": REQ, "environment": "PROD"}, "QA, SIT, UAT")):
            refused = await client.call_tool("find_tests_to_run", wrong)
            assert refused.is_error and why in words(refused)


async def test_propose_approve_explain():
    async with Client(server.build(), extensions=APPS) as client:
        asked = await client.call_tool("propose_test_run", CHOICE)
        run_id, ticket = id_of(asked), asked.meta[core.TICKET]
        assert ticket not in words(asked) and ticket not in str(drawn(asked))
        assert "It is the newest QA run." in words(asked) and "Only a person" in words(asked)
        waiting = saved(run_id)
        assert waiting.state == WAITING and waiting.cost_usd == 0 and waiting.model.endswith("(reported)")
        assert [s["tool"] for s in waiting.steps] == ["get_requirement_trace", "get_test_case", "run_test_case"]
        found = await client.call_tool("find_tests_to_run", {"requirement": REQ})
        assert f"Run {run_id}" in words(found) and "waiting for approval" in words(found)

        done = await client.call_tool("decide_test_run", say_yes(asked, reviewer=" Test  Fixture ", note="go"))
        run = saved(run_id)
        assert run.state == APPROVED and (run.decision.decided_by, run.decision.note) == ("Test Fixture", "go")
        assert run.result["outcome"] in words(done) and "explain_test_run" in words(done)
        assert core.TICKET not in (done.meta or {})

        told = await client.call_tool("explain_test_run", {"run": run_id, "summary": good_summary(run)})
        run = saved(run_id)
        assert run.state == agent.COMPLETE and run.summary == good_summary(run) and run.summary in words(told)
        assert run.cost_usd == 0 and count(AgentExecution, run_id) == 1
        again = await client.call_tool("explain_test_run", {"run": run_id, "summary": good_summary(run)})
        assert again.is_error and "finished" in words(again)


async def test_a_rejection_ends_the_run():
    async with Client(server.build(), extensions=APPS) as client:
        asked = await client.call_tool("propose_test_run", CHOICE)
        over = await client.call_tool("decide_test_run", say_yes(asked, action="reject", note="not now"))
        run = saved(id_of(asked))
        assert run.state == agent.REJECTED and run.decision.note == "not now" and "Nothing ran" in words(over)
        assert count(AgentExecution, run.id) == 0
        refused = await client.call_tool("explain_test_run", {"run": run.id, "summary": "x"})
        assert refused.is_error and "rejected" in words(refused)


async def test_two_clicks_and_two_views_count_once():
    async with Client(server.build(), extensions=APPS) as client:
        asked = await client.call_tool("propose_test_run", CHOICE)
        run_id = id_of(asked)
        other = await client.call_tool("show_test_run", {"run": str(run_id)})     # a view sends text
        assert not (await client.call_tool("decide_test_run", say_yes(asked))).is_error
        assert "out of date" in words(await client.call_tool("decide_test_run", say_yes(asked)))
        late = await client.call_tool("decide_test_run", say_yes(other, action="reject"))
        assert late.is_error and "already decided" in words(late)
        assert count(AgentApproval, run_id) == count(AgentExecution, run_id) == 1


async def test_the_model_cannot_approve():
    app = server.build()
    async with Client(app, extensions=APPS) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert tools["decide_test_run"].meta["ui"]["visibility"] == ["app"]
        asked = await client.call_tool("propose_test_run", CHOICE)
        run_id = id_of(asked)
        early = await client.call_tool("explain_test_run", {"run": run_id, "summary": "It is approved. PASS"})
        assert early.is_error and "waits for a person" in words(early)
        for guess in ("", str(run_id), "approve"):
            assert (await client.call_tool("decide_test_run", say_yes(asked, ticket=guess))).is_error
        for wrong in ({"reviewer": " "}, {"action": "explain"}):
            assert (await client.call_tool("decide_test_run", say_yes(asked, **wrong))).is_error
    async with Client(app) as client:       # no views: no ticket, and a real one is refused
        shown = await client.call_tool("show_test_run", {"run": run_id})
        assert core.TICKET not in (shown.meta or {}) and "Only a person" in words(shown)
        refused = await client.call_tool("decide_test_run", say_yes(asked))
        assert refused.is_error and "Only a person" in words(refused)
    assert saved(run_id).state == WAITING and count(AgentApproval, run_id) == 0


@pytest.mark.parametrize("change, why", [
    ({"test": NOT_AUTOMATED}, "CANDIDATE"), ({"test": "TC-9999"}, "no test case|No test case"),
    ({"test": "TC-0058"}, "not linked"), ({"build": " "}, "build_id is required")])
async def test_a_refused_proposal_leaves_nothing_waiting(change, why):
    async with Client(server.build(), extensions=APPS) as client:
        refused = await client.call_tool("propose_test_run", {**CHOICE, **change})
    assert refused.is_error and any(w in words(refused) for w in why.split("|"))
    with get_engine().connect() as conn:
        check = can_start(conn, REQ)
    assert check.ok     # and the attempt is on record, ended
    assert saved(check.latest_run_id).state == agent.INCOMPLETE and f"run {check.latest_run_id}" in words(refused)


async def test_one_request_waits_at_a_time():
    async with Client(server.build(), extensions=APPS) as client:
        run_id = id_of(await client.call_tool("propose_test_run", CHOICE))
        second = await client.call_tool("propose_test_run", {**CHOICE, "build": OLDER})
        assert second.is_error and f"run {run_id}" in words(second)
        listed = await client.call_tool("show_test_run", {})
        runs = drawn(listed)["data"]["runs"]
        assert run_id in [r["id"] for r in runs if r["state"] == WAITING] and runs[0]["state"] == WAITING
        assert f"Run {run_id}" in words(listed) and core.TICKET not in (listed.meta or {})
        assert (await client.call_tool("show_test_run", {"run": 2**40})).is_error


async def test_an_older_build_carries_the_warning():
    async with Client(server.build(), extensions=APPS) as client:
        asked = await client.call_tool("propose_test_run", {**CHOICE, "build": OLDER})
        id_of(asked)
        assert "Warning: Not the newest run" in words(asked) and NEWEST in words(asked)


async def test_a_bad_summary_does_not_use_up_the_run():
    async with Client(server.build(), extensions=APPS) as client:
        asked = await client.call_tool("propose_test_run", CHOICE)
        await client.call_tool("decide_test_run", say_yes(asked))
        run = saved(id_of(asked))
        for bad, why in (("", "is empty"), (good_summary(run) + " Ready to release.", "talks about releases"),
                         (good_summary(run).replace(run.result["replay_of"], "a run"), "replay_of")):
            refused = await client.call_tool("explain_test_run", {"run": run.id, "summary": bad})
            assert refused.is_error and why in words(refused) and "2 to 4 plain sentences" in words(refused)
        assert saved(run.id).state == APPROVED
        await client.call_tool("explain_test_run", {"run": run.id, "summary": good_summary(run)})
        assert saved(run.id).summary == good_summary(run)


async def test_a_change_after_the_view_was_opened_asks_again():
    newer = data_change(f"""
        INSERT INTO test_execution (test_case_id, release_id, environment, executed_at, outcome, build_id,
                                    project_id, external_id, source_file_id, source_row, source_payload)
        SELECT e.test_case_id, e.release_id, 'QA', '2099-01-01', 'PASS', 'build-9998', e.project_id, 'EX-MCP-NEW',
               e.source_file_id, e.source_row, e.source_payload
        FROM test_execution e JOIN test_case t ON t.id = e.test_case_id JOIN project p ON p.id = t.project_id
        WHERE t.external_id = '{TEST}' AND p.key = 'REFERENCE' LIMIT 1""",
        "DELETE FROM test_execution WHERE external_id = 'EX-MCP-NEW'")
    async with Client(server.build(), extensions=APPS) as client:
        asked = await client.call_tool("propose_test_run", CHOICE)
        run_id = id_of(asked)
        with newer:
            again = await client.call_tool("decide_test_run", say_yes(asked))
            assert saved(run_id).state == WAITING and count(AgentApproval, run_id) == 0
            assert "Nothing ran" in words(again) and "build-9998" in words(again)
            assert any("build-9998" in w for w in drawn(again)["data"]["run"]["changed"])
            assert not (await client.call_tool("decide_test_run", say_yes(again))).is_error
        assert saved(run_id).state == APPROVED


async def test_a_test_that_may_no_longer_run_and_an_expired_run():
    change = ("UPDATE test_case SET status = '{}' WHERE external_id = '" + TEST + "' "
              "AND project_id = (SELECT id FROM project WHERE key = 'REFERENCE')")
    async with Client(server.build(), extensions=APPS) as client:
        asked = await client.call_tool("propose_test_run", CHOICE)
        with data_change(change.format("NEEDS_REVIEW"), change.format("ACTIVE")):
            over = await client.call_tool("decide_test_run", say_yes(asked))
        assert saved(id_of(asked)).state == NO_LONGER_ELIGIBLE and "NEEDS_REVIEW" in words(over)
        asked = await client.call_tool("propose_test_run", CHOICE)
        with get_engine().begin() as conn:
            conn.execute(text("UPDATE agent_pause SET expires_at = now() - interval '1 minute' "
                              "WHERE agent_run_id = :id"), {"id": id_of(asked)})
        over = await client.call_tool("decide_test_run", say_yes(asked))
        assert saved(id_of(asked)).state == EXPIRED and "no decision was recorded" in words(over)


async def test_a_build_with_nothing_recorded_ends_at_the_approval():
    async with Client(server.build(), extensions=APPS) as client:
        asked = await client.call_tool("propose_test_run", {**CHOICE, "build": "build-0000"})
        assert "No recorded run" in words(asked)
        over = await client.call_tool("decide_test_run", say_yes(asked))
        assert saved(id_of(asked)).state == agent.NO_EVIDENCE and "no recorded result" in words(over)


async def test_the_web_app_cannot_pay_for_a_run_started_here():
    """Approve and Continue there call resume_run without a turn_fn. The run must stay as it is, so the
    assistant can still explain it. (No model can be reached: see the fixture.)"""
    from fastapi.testclient import TestClient

    from delivery_assurance.web.app import app
    web = TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"}, follow_redirects=False)
    async with Client(server.build(), extensions=APPS) as client:
        asked = await client.call_tool("propose_test_run", CHOICE)
        run_id = id_of(asked)
        web.post(f"/agent/{run_id}/decide", data={"reviewer": "Dana Lee", "action": "approve",
                                                  "version": saved(run_id).version})
        web.post(f"/agent/{run_id}/continue")
        with pytest.raises(agent_runs.StartedElsewhere):
            agent_runs.resume_run(run_id)
        run = saved(run_id)
        assert run.state == APPROVED and run.result and run.decision.decided_by == "Dana Lee"
        done = await client.call_tool("explain_test_run", {"run": run_id, "summary": good_summary(run)})
        assert not done.is_error and saved(run_id).state == agent.COMPLETE


async def test_a_run_of_the_paid_agent_is_decided_here_but_not_explained(monkeypatch):
    """Its record names the paid model as the author, so this assistant's words can't go under that name."""
    monkeypatch.setattr(test_runs, "options_for", lambda ctx: {"model": "paid-model"})
    async with Client(server.build(), extensions=APPS) as client:
        asked = await client.call_tool("propose_test_run", CHOICE)
        run_id = id_of(asked)
        try:
            done = await client.call_tool("decide_test_run", say_yes(asked))
            assert saved(run_id).state == APPROVED and "paid AI call" in words(done)
            summary = good_summary(saved(run_id))
            refused = await client.call_tool("explain_test_run", {"run": run_id, "summary": summary})
            assert refused.is_error and "web app's own agent" in words(refused)
        finally:                            # so the clean-up knows it as this file's
            with get_engine().begin() as conn:
                conn.execute(text("UPDATE agent_run SET model = :m WHERE id = :id"),
                             {"m": f"test{test_runs.REPORTED}", "id": run_id})


async def test_a_saved_approval_is_never_reported_as_not_recorded(monkeypatch):
    """Ending a run without a result comes after the approval is saved. Someone else may get there first."""
    real = agent_runs.resume_run

    def beaten(run_id, **kwargs):
        real(run_id, **kwargs)
        raise agent_runs.AlreadyHandled("someone else finished it")
    monkeypatch.setattr(agent_runs, "resume_run", beaten)
    async with Client(server.build(), extensions=APPS) as client:
        asked = await client.call_tool("propose_test_run", {**CHOICE, "build": "build-0000"})
        over = await client.call_tool("decide_test_run", say_yes(asked))
        assert not over.is_error and "Test Fixture approved run" in words(over)
        assert saved(id_of(asked)).decision.approved
        again = await client.call_tool("decide_test_run", say_yes(asked))
        assert again.is_error and "out of date" in words(again)
