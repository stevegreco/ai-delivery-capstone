"""W7-03: Set C (Mobile Banking) loads through set_c.toml, and coverage and readiness run on it.
Expected numbers are counted from the source files here, not copied from the output."""

import csv
import json

import pytest
from sqlalchemy import text

from delivery_assurance import adapters
from delivery_assurance.adapters.tabular import TabularAdapter
from delivery_assurance.change_impact import impacted_items, stale_tests
from delivery_assurance.db import get_engine
from delivery_assurance.readiness import assess
from delivery_assurance.rebuild import rebuild
from delivery_assurance.traceability import ac_gaps, requirement_gaps

SOURCE = TabularAdapter(adapters.HERE / "set_c.toml").dir
STORIES = json.loads((SOURCE / "user_story_export.json").read_text())
with (SOURCE / "regression_suite.csv").open(encoding="utf-8") as f:
    CASES = list(csv.DictReader(f))


@pytest.fixture(scope="module", autouse=True)
def rebuilt():
    with get_engine().begin() as c:
        rebuild(c)


@pytest.fixture
def conn():
    with get_engine().connect() as c:
        yield c


def test_everything_loads_and_only_the_missing_dates_are_reported(conn):
    counts = {t: conn.execute(text(f"""SELECT count(*) FROM {t} x JOIN project p ON p.id = x.project_id
                                       WHERE p.key = 'SET_C'""")).scalar_one()
              for t in ("requirement", "user_story", "acceptance_criterion", "test_case",
                        "test_execution", "requirement_change")}
    assert counts == {"requirement": 5, "user_story": len(STORIES), "test_case": len(CASES),
                      "acceptance_criterion": sum(len(s["acceptanceHints"]) for s in STORIES),
                      "test_execution": len(CASES), "requirement_change": 3}
    issues = conn.execute(text("""SELECT d.check_name, d.severity, count(*) FROM dq_issue d
        JOIN ingestion_run r ON r.id = d.ingestion_run_id JOIN project p ON p.id = r.project_id
        WHERE p.key = 'SET_C' GROUP BY 1, 2""")).all()
    assert [tuple(i) for i in issues] == [("undated_run", "WARNING", 55)]


def test_train_7_needs_review(conn):
    result = assess(conn, "Train-7", "SET_C")
    assert result.decision == "REVIEW_REQUIRED" and requirement_gaps(conn, "Train-7", "SET_C") == []
    in_scope = [c for c in CASES if c["Feature"] != "MBF-03"]    # Train-8's feature
    found = {rule: {r["item"] for r in result.reasons if r["rule"] == rule}
             for rule in {r["rule"] for r in result.reasons}}
    assert found == {
        "LATEST_RUN_FAIL": {c["Case"] for c in in_scope if c["Last Result"] == "FAIL"},
        "LATEST_RUN_NOT_RUN": {c["Case"] for c in in_scope if c["Last Result"] == "NOT_RUN"},
        "STALE_TEST": {c["Case"] for c in in_scope if c["Feature"] == "MBF-01" and c["Last Result"] == "PASS"}}


def test_only_the_approved_change_puts_a_pass_in_doubt(conn):
    # nfr_and_security_requirements.pdf §7: Card Controls tests may be stale after CR-901. CR-902
    # (in Review) and CR-903 (Proposed) are not agreed, so they are forecasts.
    assert {(s["rule"], s["requirement"], s["evidence"][-1]) for s in stale_tests(conn, None, "SET_C")} == {
        ("STALE_UNDATED", "MBF-01", "CR-901")}
    forecast = {r["change_id"]: r["forecast"] for r in impacted_items(conn, project="SET_C")}
    assert forecast == {"CR-901": False, "CR-902": True, "CR-903": True}


def test_train_8_has_no_scope_so_it_is_not_ready(conn):
    result = assess(conn, "Train-8", "SET_C")
    assert (result.decision, [r["rule"] for r in result.reasons]) == ("REVIEW_REQUIRED", ["NO_SCOPE"])


def test_vague_hints_load_as_drafts_not_agreed_criteria(conn):
    rows = ac_gaps(conn, "Train-7", "SET_C")
    assert {r["category"] for r in rows} == {"NOT_READY"}
    assert len(rows) == sum(len(s["acceptanceHints"]) for s in STORIES if s["featureRef"] != "MBF-03")
    vague = conn.execute(text("""SELECT DISTINCT r.external_id FROM acceptance_criterion a
        JOIN requirement r ON r.id = a.requirement_id JOIN project p ON p.id = a.project_id
        WHERE p.key = 'SET_C' AND a.criterion = 'easy and quick'""")).scalars().all()
    assert vague == ["MBF-01"]
