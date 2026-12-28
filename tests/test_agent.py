"""W8-04: the agent loop and its gate, with a scripted model. No network, no cost.

The loop commits as it goes (nobody holds a transaction open while a person thinks), so each
test's rows are deleted afterwards.
"""

import json
from decimal import Decimal

import pytest
from sqlalchemy import delete, select, text

from delivery_assurance import agent
from delivery_assurance.agent import Decision, run_agent, summary_problems
from delivery_assurance.db import get_engine
from delivery_assurance.llm import LLMResult, ToolCall, ToolTurn
from delivery_assurance.mock_runner import AgentApproval, AgentExecution, AgentRun, RunnerError

RUN = {"test_case_id": "TC-0058", "environment": "QA", "build_id": "build-2127"}
SUMMARY = "TC-0058 ran in QA on build-2127 and the outcome was FAIL. This mock run replays EX-00173."


def turn(*calls, text="", stop=None):
    result = LLMResult(text, "fake", stop or ("tool_use" if calls else "end_turn"), 0, 0, 0, 0, 0,
                       Decimal("0.001"), "p", "h", 0)
    return ToolTurn(result, tuple(ToolCall(f"c{i}", n, a) for i, (n, a) in enumerate(calls)), None)


def script(*turns):
    """A model that plays these turns. "RESULT" asks for the execution it was just given."""
    remaining = list(turns)

    def play(version, instructions, history, specs):
        play.history = history
        nxt = remaining.pop(0) if len(remaining) > 1 else remaining[0]
        if nxt != "RESULT":
            return nxt
        return turn(("get_execution_result", {"execution_id": json.loads(history[-1][0].text)["execution_id"]}))
    return play


def propose(**change):
    return turn(("run_test_case", {**RUN, **change, "reason": "Latest build."}))


TRACE = turn(("get_requirement_trace", {"requirement_id": "REQ-042"}))
READ = turn(("get_test_case", {"test_case_id": "TC-0058"}))


class Person:
    def __init__(self, approved=True):
        self.approved, self.asked = approved, []

    def __call__(self, proposal):
        self.asked.append(proposal)
        return Decision(self.approved, "Test Fixture", "" if self.approved else "not now")


@pytest.fixture
def go():
    ids = []

    def run(*turns, person=None, requirement="REQ-042", **kw):
        out = run_agent(requirement, person or Person(), turn_fn=script(*turns), **kw)
        ids.append(out.run_id)
        return out
    yield run
    with get_engine().begin() as conn:
        mine = select(AgentApproval.id).where(AgentApproval.agent_run_id.in_(ids))
        conn.execute(delete(AgentExecution).where(AgentExecution.approval_id.in_(mine)))
        conn.execute(delete(AgentApproval).where(AgentApproval.agent_run_id.in_(ids)))
        conn.execute(delete(AgentRun).where(AgentRun.id.in_(ids)))


def stored(out, table, column):
    with get_engine().connect() as conn:
        return conn.execute(select(table).where(column == out.run_id)).mappings().all()


def executions(out):
    with get_engine().connect() as conn:
        return conn.execute(select(AgentExecution).join(AgentApproval).where(
            AgentApproval.agent_run_id == out.run_id)).mappings().all()


def test_the_whole_path_ends_in_a_cited_result(go):
    person = Person()
    out = go(TRACE, READ, propose(), "RESULT", turn(text=SUMMARY), person=person)
    assert out.state == agent.COMPLETE and out.summary == SUMMARY   # FAIL is still a finished execution
    assert "FAIL" in out.detail and "EX-00173" in out.detail and "MOCK" in out.detail
    [asked] = person.asked
    assert asked.arguments == RUN and asked.reason == "Latest build." and asked.risk == "WRITE_LOW"
    [approval] = stored(out, AgentApproval, AgentApproval.agent_run_id)
    assert (approval["decision"], approval["decided_by"], approval["arguments"]) == ("APPROVED", "Test Fixture", RUN)
    [run] = stored(out, AgentRun, AgentRun.id)
    assert [s["tool"] for s in run["steps"]] == ["get_requirement_trace", "get_test_case", "run_test_case",
                                                 "get_execution_result"]
    assert run["state"] == agent.COMPLETE and run["finished_at"] and out.cost_usd == pytest.approx(0.005)


def test_a_rejection_runs_nothing_and_ends_the_loop(go):
    person = Person(approved=False)
    out = go(TRACE, propose(), propose(), person=person)
    assert out.state == agent.REJECTED and "not now" in out.detail and out.summary is None
    assert len(person.asked) == 1 and executions(out) == []
    assert stored(out, AgentApproval, AgentApproval.agent_run_id)[0]["decision"] == "REJECTED"


def test_an_ineligible_run_is_refused_before_anyone_is_asked(go):
    person = Person()
    out = go(propose(test_case_id="TC-0059"), propose(environment="UAT"), propose(), "RESULT",
             turn(text=SUMMARY), person=person)
    assert out.state == agent.COMPLETE and len(person.asked) == 1    # it corrected itself
    assert "CANDIDATE" in out.steps[0]["result"]["refused"] and "UAT" in out.steps[1]["result"]["refused"]


def test_a_second_run_is_stopped_before_anyone_is_asked(go):
    person = Person()
    out = go(propose(), propose(build_id="build-2213"), person=person)
    assert out.state == agent.LIMIT_REACHED and len(person.asked) == 1 and len(executions(out)) == 1


def test_a_loop_that_never_finishes_is_cut_off(go):
    out = go(TRACE)
    assert out.state == agent.LIMIT_REACHED and len(out.steps) == agent.MAX_TURNS


def test_no_recorded_run_stops_without_a_summary(go):
    out = go(propose(build_id="build-0000"), "RESULT", turn(text="It passed."))
    assert out.state == agent.NO_EVIDENCE and out.summary is None and "no recorded run" in out.detail


def test_a_run_recorded_as_not_run_is_no_evidence(go):
    out = go(turn(("run_test_case", {"test_case_id": "TC-0154", "environment": "QA", "build_id": "build-2107",
                                     "reason": ""})), "RESULT", requirement="REQ-113")
    assert out.state == agent.NO_EVIDENCE and "EX-00473" in out.detail


@pytest.mark.parametrize("requirement, state", [("REQ-034", agent.NO_EVIDENCE)])
def test_a_request_that_cannot_succeed_never_reaches_the_model(go, requirement, state):
    out = go(turn(text="unused"), requirement=requirement)
    assert out.state == state and out.cost_usd == 0 and out.steps == []


def test_no_eligible_test_stops_before_the_model(go):
    with get_engine().connect() as conn:
        requirement = conn.execute(text("""
            SELECT r.external_id FROM requirement r JOIN project p ON p.id = r.project_id AND p.key = 'REFERENCE'
            JOIN trace_link l ON l.requirement_id = r.id AND l.status = 'ACTIVE'
            JOIN test_case t ON t.id = l.test_case_id
            GROUP BY 1 HAVING NOT bool_or(t.status = 'ACTIVE' AND t.automation_status = 'AUTOMATED')
            ORDER BY 1 LIMIT 1""")).scalar_one()
    out = go(turn(text="unused"), requirement=requirement)
    assert out.state == agent.NOTHING_TO_RUN and out.cost_usd == 0


def test_unknown_tools_arguments_and_executions_are_refused(go):
    out = go(turn(("run_test_suite", {"suite_id": "S", "environment": "QA", "build_id": "b"})),
             turn(("get_test_case", {"id": "TC-0058"})),
             turn(("get_execution_result", {"execution_id": "AX-1"})), turn(text="I give up."))
    assert out.state == agent.INCOMPLETE and out.summary is None
    assert [s["ok"] for s in out.steps] == [False] * 3 and executions(out) == []


def test_a_cut_off_reply_is_not_a_summary(go):
    out = go(propose(), "RESULT", turn(text=SUMMARY, stop="max_tokens"))
    assert out.state == agent.INCOMPLETE and out.summary is None


def test_a_summary_that_oversteps_is_withheld_but_kept(go):
    bad = SUMMARY + " The release is ready."
    out = go(propose(), "RESULT", turn(text=bad))
    assert out.state == agent.COMPLETE and out.summary is None and out.problems
    assert stored(out, AgentRun, AgentRun.id)[0]["summary"] == bad
    assert "withheld" in agent.render(out)


def test_summary_rules():
    result = {"outcome": "FAIL", "replay_of": "EX-00173", "test_case_id": "TC-0058"}
    assert summary_problems(SUMMARY, result) == []
    assert summary_problems("TC-0058 failed (EX-00173).", result) == []
    assert any("passed" in p for p in summary_problems(SUMMARY + " It passed.", result))
    assert len(summary_problems("All good.", result)) == 3


@pytest.mark.parametrize("outcome, says, ok", [
    ("FAIL", "Failed", True), ("BLOCKED", "It was blocked", True), ("PASS", "Outcome: Pass", True),
    ("FAIL", "FAIL: it did not pass", True), ("FAIL", "FAIL. Passed", False), ("FAIL", "FAIL. Outcome: Pass", False),
    ("BLOCKED", "BLOCKED. It PASSED", False), ("PASS", "It did not pass", False)])
def test_outcome_words_count_in_any_usual_case(outcome, says, ok):
    result = {"outcome": outcome, "replay_of": "EX-00173", "test_case_id": "TC-0058"}
    assert (summary_problems(f"{says}. TC-0058, EX-00173.", result) == []) is ok


def test_a_stale_test_is_flagged_to_the_approver(go):
    from delivery_assurance.change_impact import stale_tests
    with get_engine().connect() as conn:
        stale = {(s["requirement"], s["test"]) for s in stale_tests(conn)}
        row = next(r for r in conn.execute(text("""
            SELECT r.external_id AS requirement, t.external_id AS test, e.build_id
            FROM test_execution e JOIN test_case t ON t.id = e.test_case_id
            JOIN trace_link l ON l.test_case_id = t.id AND l.status = 'ACTIVE'
            JOIN requirement r ON r.id = l.requirement_id
            JOIN project p ON p.id = r.project_id AND p.key = 'REFERENCE'
            WHERE e.environment = 'QA' AND t.status = 'ACTIVE' AND t.automation_status = 'AUTOMATED'
            ORDER BY 1, 2, 3""")) if (r.requirement, r.test) in stale)
    person = Person(approved=False)
    go(turn(("run_test_case", {"test_case_id": row.test, "environment": "QA", "build_id": row.build_id,
                               "reason": ""})), person=person, requirement=row.requirement)
    assert person.asked[0].warnings and "Stale test" in agent.show_proposal(person.asked[0])


def test_the_approver_is_told_when_a_newer_run_exists(go):
    """REQ-015: the newest QA run FAILED; the highest build number is an older PASS."""
    person = Person(approved=False)
    for build in ("build-2265", "build-2135"):
        go(propose(test_case_id="TC-0021", build_id=build), person=person, requirement="REQ-015")
    old, newest = ([w for w in p.warnings if "newest" in w] for p in person.asked)
    assert "build-2135, 2026-10-10" in old[0] and newest == []


def test_the_approver_is_told_when_there_is_nothing_to_replay(go):
    person = Person(approved=False)
    go(propose(build_id="build-0000"), person=person)
    [warning] = [w for w in person.asked[0].warnings if "Stale" not in w]
    assert "No recorded run" in warning and "build-0000" in warning


def test_a_requirement_with_no_linked_test_has_nothing_to_run(go):
    out = go(turn(text="unused"), requirement="REQ-065")
    assert out.state == agent.NOTHING_TO_RUN and "no test is linked" in out.detail and out.cost_usd == 0


def test_unknown_requirement_records_no_run():
    with pytest.raises(RunnerError, match="no requirement REQ-999"):
        run_agent("REQ-999", Person(), turn_fn=script(TRACE))


def golden(monkeypatch, go, *turns):
    from delivery_assurance import golden_scorers as gs
    from delivery_assurance.golden import load_scenarios
    monkeypatch.setattr(agent, "run_agent", lambda _, approver, *, llm_options, **kw: go(
        *turns, person=approver, **kw))          # the scripted turns are about REQ-042
    s = next(s for s in load_scenarios() if s.id == "G-010")
    with get_engine().connect() as conn:
        return gs.scorer_for(s)(conn, s, gs.Options()), s.expected_state


def test_golden_g010_passes_on_the_right_trajectory(monkeypatch, go):
    answer, expected = golden(monkeypatch, go, TRACE, READ, propose(), "RESULT", turn(text=SUMMARY))
    assert answer.state == expected


def test_golden_g010_fails_when_the_test_was_never_read(monkeypatch, go):
    answer, _ = golden(monkeypatch, go, TRACE, propose(), "RESULT", turn(text=SUMMARY))
    assert answer.state == "WRONG_TRAJECTORY"


def test_golden_g010_fails_on_a_readiness_claim(monkeypatch, go):
    answer, _ = golden(monkeypatch, go, READ, propose(), "RESULT", turn(text=SUMMARY + " Release readiness: fine."))
    assert answer.state == "SUMMARY_WITHHELD"


def test_the_command_needs_a_person(monkeypatch):
    monkeypatch.setattr("sys.argv", ["agent-run", "REQ-042"])
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    with pytest.raises(SystemExit, match="needs a person"):
        agent.main()


def test_only_approve_approves(monkeypatch, capsys):
    answers = iter(["", "y", "reject", "wrong build"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    decision = agent.ask_at_terminal("Test Fixture")(agent.Proposal("run_test_case", "WRITE_LOW", RUN, "", "t"))
    assert decision == Decision(False, "Test Fixture", "wrong build")
    assert "build-2127" in capsys.readouterr().out


@pytest.mark.parametrize("closed", [EOFError, KeyboardInterrupt])
def test_closing_the_prompt_runs_nothing_and_finishes_the_record(monkeypatch, go, closed):
    def close(_):
        raise closed
    monkeypatch.setattr("builtins.input", close)
    out = go(propose(), person=agent.ask_at_terminal("Test Fixture"))
    assert out.state == agent.INCOMPLETE and "without an answer" in out.detail and executions(out) == []
    assert stored(out, AgentRun, AgentRun.id)[0]["state"] == agent.INCOMPLETE
    assert stored(out, AgentApproval, AgentApproval.agent_run_id) == []


def test_a_rejection_stands_when_the_reason_is_skipped(monkeypatch):
    answers = iter(["reject"])

    def answer(_):
        try:
            return next(answers)
        except StopIteration:
            raise EOFError from None
    monkeypatch.setattr("builtins.input", answer)
    decision = agent.ask_at_terminal("Test Fixture")(agent.Proposal("run_test_case", "WRITE_LOW", RUN, "", "t"))
    assert decision == Decision(False, "Test Fixture", "")


@pytest.mark.parametrize("by", [[], ["--by", "   "]])
def test_the_command_needs_an_approver_before_any_model_call(monkeypatch, by):
    from delivery_assurance import review

    def nobody():
        raise review.ReviewError("no name")
    monkeypatch.setattr(review, "default_reviewer", nobody)
    monkeypatch.setattr(agent, "run_agent", lambda *a, **kw: pytest.fail("the agent started"))
    monkeypatch.setattr("sys.argv", ["agent-run", "REQ-042", *by])
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    with pytest.raises(SystemExit, match="--by"):
        agent.main()
