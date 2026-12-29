"""W8-27: results recorded by hand, retired tests and the demo's criterion rule.
Everything rolls back, and nothing is recorded under a real person's name. No LLM calls."""

from datetime import date, timedelta

import pytest
from sqlalchemy import inspect, text

from delivery_assurance import test_log as log
from delivery_assurance.change_impact import stale_tests
from delivery_assurance.readiness import assess
from delivery_assurance.rebuild import rebuild
from delivery_assurance.test_log import TestLogError
from test_web_release import conn  # noqa: F401  (fixture)
from test_web_requirement import approved_test
from test_web_reviews import client  # noqa: F401  (fixture)
from test_web_reviews import conn as database  # noqa: F401  (fixture)

# ruff: noqa: F811
ME = "Dana Lee"


@pytest.fixture(autouse=True)
def nothing_recorded(conn):
    """The demo as `rebuild-db` leaves it, whatever was recorded in this database by hand."""
    if inspect(conn).has_table("test_log"):
        conn.execute(text("DELETE FROM test_execution WHERE test_log_id IS NOT NULL"))
        conn.execute(text("UPDATE test_case SET status = 'ACTIVE' WHERE status = 'RETIRED'"))
        conn.execute(text("DELETE FROM test_log"))


def add(conn, test, action, **fields):
    if action == "RESULT":
        fields = {"outcome": "PASS", "build": "build-9002", "ran_on": date.today(), **fields}
    return log.record(conn, "DEMO", "D27.01", test, action, **{"person": ME, "note": "Checked by hand", **fields})


def rules(conn) -> set[tuple[str, str]]:
    return {(r["rule"], r["item"]) for r in assess(conn, "D27.01", "DEMO").reasons if r["impact"] != "INFO"}


# --- What may be recorded -------------------------------------------------------------------

def test_a_result_only_counts_from_the_day_it_ran(conn):
    """TC-901 last passed on Dec 1. A run from before the change, recorded today, proves nothing new."""
    add(conn, "TC-901", "RESULT", ran_on=date(2026, 12, 2))
    assert "TC-901" in {s["test"] for s in stale_tests(conn, project="DEMO")}
    add(conn, "TC-901", "RESULT")
    assert "TC-901" not in {s["test"] for s in stale_tests(conn, project="DEMO")}
    add(conn, "TC-901", "RESULT", outcome="FAIL")                      # the later of two on one day
    assert ("LATEST_RUN_FAIL", "TC-901") in rules(conn)


@pytest.mark.parametrize("fields, says", [
    (dict(person=" "), "name"), (dict(note=" "), "shows"), (dict(build=""), "build"), (dict(outcome="FINE"), "passed"),
    (dict(ran_on=None), "day"), (dict(ran_on=date.today() + timedelta(days=1)), "future")])
def test_an_incomplete_result_is_refused(conn, fields, says):
    with pytest.raises(TestLogError, match=says):
        add(conn, "TC-901", "RESULT", **fields)
    assert log.history(conn, "DEMO") == []


def test_only_an_active_test_of_the_release_in_the_demo_project(conn):
    with pytest.raises(TestLogError, match="DEMO only"):
        log.record(conn, "REFERENCE", "R26.10", "TC-0001", "RETIRE", person=ME, note="No")
    with pytest.raises(TestLogError, match="isn't a test of anything"):
        add(conn, "TC-999", "RETIRE")
    add(conn, "TC-901", "RETIRE")
    for action in ("RETIRE", "RESULT"):
        with pytest.raises(TestLogError, match="isn't an active test"):
            add(conn, "TC-901", action)


def test_a_retired_test_can_come_back_and_both_entries_stay(conn):
    add(conn, "TC-901", "RETIRE")
    assert ("STALE_TEST", "TC-901") not in rules(conn)
    add(conn, "TC-901", "KEEP")
    assert ("STALE_TEST", "TC-901") in rules(conn)                      # kept isn't proven: it needs a run
    assert [e["action"] for e in log.history(conn, "DEMO")] == ["RETIRE", "KEEP"]


def test_what_was_recorded_survives_a_rebuild(conn):
    add(conn, "TC-901", "RETIRE")
    add(conn, "TC-902", "RESULT")
    before = rules(conn)
    rebuild(conn)
    log.materialize(conn)                                               # twice changes nothing
    assert rules(conn) == before and ("STALE_TEST", "TC-902") not in before
    assert conn.execute(text("SELECT count(*) FROM test_execution WHERE test_log_id IS NOT NULL")).scalar_one() == 1


# --- The criterion rule ------------------------------------------------------------------------

def test_one_test_per_requirement_is_not_enough_in_the_demo(client, conn):
    assert {i for r, i in rules(conn) if r == "CRITERION_NOT_TESTED"} == {"AC-902", "AC-903"}    # AC-901 was replaced
    approved_test(client, conn, "AC-902", "Day 15 is refused")
    assert {i for r, i in rules(conn) if r == "CRITERION_NOT_TESTED"} == {"AC-903"}


@pytest.mark.parametrize("project, release", [("REFERENCE", "R26.10"), ("SET_A", "R24.11"), ("SET_B", "RC-2026.10")])
def test_the_criterion_rule_leaves_other_projects_alone(client, conn, project, release):
    assert "CRITERION_NOT_TESTED" not in {r["rule"] for r in assess(conn, release, project).reasons}
    assert "Criterion without a test" not in client.get(f"/p/{project}/releases/{release}").text
