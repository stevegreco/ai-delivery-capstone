"""W8-04: the mock runner replays recorded runs, and only with an exact, unused approval.

Every write here is rolled back.
"""

from contextlib import contextmanager

import pytest
from sqlalchemy import insert, text

from delivery_assurance.db import get_engine
from delivery_assurance.mock_runner import (AgentApproval, AgentRun, ContractTool, MockRunner, RunnerError,
                                            ensure_tables, load_contract)
from delivery_assurance.readiness import assess

# REQ-042: TC-0058 can run (QA: build-2127 FAIL, build-2213 PASS); TC-0059 is only a CANDIDATE.
RUN = {"test_case_id": "TC-0058", "environment": "QA", "build_id": "build-2127"}


@contextmanager
def runner(requirement="REQ-042"):
    with get_engine().connect() as conn:
        tx = conn.begin()
        try:
            ensure_tables(conn)
            yield MockRunner(conn, requirement)
        finally:
            tx.rollback()


def approve(r: MockRunner, arguments=RUN, decision="APPROVED", tool="run_test_case") -> int:
    run = r.conn.execute(insert(AgentRun).values(
        project=r.project, requirement=r.requirement, environment=r.environment,
        prompt_version="test@v1").returning(AgentRun.id)).scalar_one()
    return r.conn.execute(insert(AgentApproval).values(
        agent_run_id=run, tool=tool, risk="WRITE_LOW", arguments=arguments, decision=decision,
        decided_by="Test Fixture").returning(AgentApproval.id)).scalar_one()


def test_every_write_needs_approval_and_so_does_an_unknown_risk():
    tools = load_contract()
    assert {n for n, t in tools.items() if t.needs_approval} == {
        "run_test_case", "run_test_suite", "create_defect_draft"}
    assert not tools["run_test_case"].requires_confirmation   # the contract alone wouldn't ask
    assert ContractTool("x", "SOMETHING_NEW", (), False).needs_approval


def test_the_trace_says_what_can_run_but_not_how_it_went():
    with runner() as r:
        trace = r.get_requirement_trace("REQ-042")
    tests = {t["test_case_id"]: t for t in trace["tests"]}
    assert tests["TC-0058"]["eligible"] and {b["build_id"] for b in tests["TC-0058"]["builds"]} == {"build-2127", "build-2213"}
    assert not tests["TC-0059"]["eligible"] and "CANDIDATE" in tests["TC-0059"]["not_eligible_because"]
    assert "PASS" not in str(trace) and "FAIL" not in str(trace)


def test_builds_are_ordered_by_run_date_not_number():
    with runner("REQ-015") as r:
        [test] = r.get_requirement_trace("REQ-015")["tests"]
    assert [(b["build_id"], b["last_run"]) for b in test["builds"]] == [
        ("build-2135", "2026-10-10"), ("build-2202", "2026-09-12"), ("build-2265", "2026-09-06")]


def test_a_run_replays_the_recorded_row():
    with runner() as r:
        done = r.run_test_case(**RUN, approval_id=approve(r))
        result = r.get_execution_result(done["execution_id"])
    assert (result["label"], result["outcome"], result["replay_of"]) == ("MOCK", "FAIL", "EX-00173")
    assert result["evidence_uri"] == "evidence://EX-00173"


def test_a_build_with_no_recorded_run_has_no_evidence():
    run = {**RUN, "build_id": "build-0000"}
    with runner() as r:
        done = r.run_test_case(**run, approval_id=approve(r, run))
        result = r.get_execution_result(done["execution_id"])
    assert result["outcome"] is None and result["replay_of"] is None


def test_an_approval_covers_one_exact_run_once():
    with runner() as r:
        for bad in (approve(r, {**RUN, "build_id": "build-2213"}), approve(r, decision="REJECTED"),
                    approve(r, tool="run_test_suite"), 0):
            with pytest.raises(RunnerError, match="no approval"):
                r.run_test_case(**RUN, approval_id=bad)
        good = approve(r)
        r.run_test_case(**RUN, approval_id=good)
        with pytest.raises(RunnerError, match="already used"):
            r.run_test_case(**RUN, approval_id=good)


@pytest.mark.parametrize("change, why", [
    ({"test_case_id": "TC-0059"}, "CANDIDATE"),
    ({"test_case_id": "TC-0008"}, "NEEDS_REVIEW"),
    ({"test_case_id": "TC-0023"}, "not linked to REQ-042"),
    ({"test_case_id": "TC-9999"}, "no test case"),
    ({"environment": "UAT"}, "for QA"),
    ({"build_id": " "}, "build_id"),
])
def test_ineligible_runs_are_refused_even_with_an_approval(change, why):
    run = {**RUN, **change}
    with runner() as r, pytest.raises(RunnerError, match=why):
        r.run_test_case(**run, approval_id=approve(r, run))


def test_other_requirements_and_unknown_executions_are_refused():
    with runner() as r:
        with pytest.raises(RunnerError, match="about REQ-042"):
            r.get_requirement_trace("REQ-001")
        for bad in ("AX-0", "EX-00173", "AX-x"):
            with pytest.raises(RunnerError, match="no execution"):
                r.get_execution_result(bad)


def test_a_mock_run_changes_no_readiness_decision():
    """D2: TC-0058's latest run in R27.01 is this FAIL, and in R26.10 a PASS. Neither may move."""
    with runner() as r:
        before = {rel: assess(r.conn, rel) for rel in ("R26.10", "R27.01")}
        count = r.conn.execute(text("SELECT count(*) FROM test_execution")).scalar_one()
        for build in ("build-2127", "build-2213"):
            run = {**RUN, "build_id": build}
            r.run_test_case(**run, approval_id=approve(r, run))
        assert {rel: assess(r.conn, rel) for rel in before} == before
        assert r.conn.execute(text("SELECT count(*) FROM test_execution")).scalar_one() == count
