"""W8-02 D2: the use case's §26 scenario, from the changed rule to the reassessed coverage, on the
synthetic DEMO project. Generating the boundary tests is paid, so a crafted draft stands in here."""

import pytest
from sqlalchemy import text

from delivery_assurance.change_impact import impacted_items, render, stale_tests
from delivery_assurance.db import get_engine
from delivery_assurance.readiness import assess
from delivery_assurance.rebuild import rebuild
from delivery_assurance.test_checks import check_test
from delivery_assurance.test_evidence import build_test_pack, load_test_target
from delivery_assurance.traceability import ac_gaps


@pytest.fixture(scope="module", autouse=True)
def rebuilt():
    with get_engine().begin() as c:
        rebuild(c)


@pytest.fixture
def conn():
    with get_engine().connect() as c:
        yield c


def test_the_change_reaches_the_story_criteria_and_tests_but_not_the_other_rule(conn):
    actions = {r["item_id"]: r["action"] for r in impacted_items(conn, project="DEMO")
               if r["item_type"] != "RUN"}
    assert actions == {"REQ-901": "NEW_TEST_REQUIRED", "US-901": "REVALIDATE",
                       "AC-901": "REGENERATE", "AC-902": "REGENERATE", "AC-903": "REGENERATE",
                       "TC-901": "REGENERATE", "TC-902": "REGENERATE"}


def test_the_old_passes_are_stale_and_put_the_release_in_review(conn):
    assert {s["test"] for s in stale_tests(conn, project="DEMO")} == {"TC-901", "TC-902"}
    result = assess(conn, "D27.01", "DEMO")
    assert result.decision == "REVIEW_REQUIRED"
    assert {r["item"] for r in result.reasons if r["rule"] == "STALE_TEST"} == {"TC-901", "TC-902"}


def test_the_new_criteria_have_no_test_yet(conn):
    assert {g["ac"] for g in ac_gaps(conn, "D27.01", "DEMO")} == {"AC-902", "AC-903"}


def test_the_report_cites_doc_07_and_leaves_out_the_reference_conflicts(conn):
    report = render(conn, project="DEMO")
    assert "DOC-07§3" in report and "Doc 07 against the CSV" not in report


def test_a_day_15_boundary_test_passes_the_value_checks_and_day_16_does_not(conn):
    pack = build_test_pack(conn, *load_test_target(conn, "AC-902", "DEMO"))

    def problems(day: str) -> list[str]:
        draft = {"title": f"Standard refund on day {day} is rejected", "test_type": "BOUNDARY",
                 "preconditions": "A delivered order for a standard customer",
                 "steps": [f"Submit a refund {day} days after delivery"],
                 "expected_result": "The refund is rejected.", "endpoint": None, "expected_status": None,
                 "values": [{"name": "days after delivery", "value": day, "source": "DERIVED",
                             "cite": 1, "limit": "14 days"}], "cites": [1]}
        return [p.problem for p in check_test(1, draft, pack)]

    assert problems("15") == []
    assert "BAD_VALUE" in problems("16")


def test_the_demo_never_reaches_the_reference_project(conn):
    assert "CR-901" not in {r["change_id"] for r in impacted_items(conn)}
    assert not {s["test"] for s in stale_tests(conn)} & {"TC-901", "TC-902", "TC-903"}


def test_demo_drafts_stay_out_of_the_web_apps_queue(conn):
    """The app shows the reference project only, so a DEMO draft would link to a missing page."""
    from fastapi.testclient import TestClient

    from delivery_assurance.review_queue import test_rows
    from delivery_assurance.web.app import app
    from delivery_assurance.web.core import db
    from test_review_tests import generated

    made = generated(conn)                       # rolled back when the fixture's connection closes
    conn.execute(text("UPDATE test_candidate SET project = 'DEMO', source_ac = 'AC-902', "
                      "requirement = 'REQ-901' WHERE id = :id"), {"id": made})
    assert made in {r["id"] for r in test_rows(conn)}
    assert made not in {r["id"] for r in test_rows(conn, project="REFERENCE")}
    app.dependency_overrides[db] = lambda: conn
    try:
        page = TestClient(app, base_url="http://localhost").get("/review")
        assert page.status_code == 200 and f"/review/T{made}" not in page.text
    finally:
        app.dependency_overrides.pop(db)
