"""W2-04: readiness rules, checked against the reference data."""

import pytest

from delivery_assurance.db import get_engine
from delivery_assurance.readiness import assess, decide, render


def reasons(release: str, rule: str) -> list[tuple]:
    with get_engine().connect() as conn:
        result = assess(conn, release)
    return [(r["requirement"], (r["evidence"] or [None])[0])
            for r in result.reasons if r["rule"] == rule]


def test_decide_takes_the_worst_impact():
    assert decide([]) == "READY"
    assert decide([{"impact": "INFO"}]) == "READY"
    assert decide([{"impact": "INFO"}, {"impact": "REVIEW_REQUIRED"}]) == "REVIEW_REQUIRED"
    assert decide([{"impact": "REVIEW_REQUIRED"}, {"impact": "BLOCKED"}]) == "BLOCKED"


def test_open_s1_blocks_r26_10():
    # G-007: an open S1 is release blocking (Doc 05 §4).
    assert reasons("R26.10", "OPEN_S1_DEFECT") == [("REQ-009", "DEF-0010")]


def test_open_s2_follows_the_requirement_not_the_logged_release():
    # R4: DEF-0040 and DEF-0085 were logged in R26.11 but sit on R26.10 requirements.
    assert reasons("R26.10", "OPEN_S2_DEFECT") == [
        ("REQ-040", "DEF-0040"), ("REQ-043", "DEF-0044"),
        ("REQ-098", "DEF-0081"), ("REQ-101", "DEF-0085")]


def test_unknown_release_is_an_error():
    with get_engine().connect() as conn, pytest.raises(ValueError):
        assess(conn, "R99.99")


def test_uncovered_blocking_requirements_match_g002_per_release():
    # The G-002 baseline split by release. Each has no ACTIVE test on an ACTIVE link.
    assert [r for r, _ in reasons("R26.10", "UNCOVERED_BLOCKING")] == [
        "REQ-005", "REQ-021", "REQ-059", "REQ-065", "REQ-072"]
    with get_engine().connect() as conn:
        r26_11 = assess(conn, "R26.11").reasons
    req_090 = next(r for r in r26_11 if r["requirement"] == "REQ-090")
    # A P0 whose two tests are still NEEDS_REVIEW: evidence names them.
    assert (req_090["rule"], req_090["evidence"]) == ("UNCOVERED_BLOCKING", ["REQ-090", "TC-0119", "TC-0120"])


def test_no_p1_review_gaps_in_reference_data():
    # Every uncovered P0/P1 in the reference data is also release-blocking.
    assert reasons("R26.10", "UNCOVERED_P1") == []


def test_failing_latest_run_in_this_release_needs_review():
    # R5: TC-0131 (REQ-098, P0) last ran in R26.10 as EX-00394, which failed.
    with get_engine().connect() as conn:
        result = assess(conn, "R26.10")
    fail = [r for r in result.reasons if r["rule"] == "LATEST_RUN_FAIL"]
    assert ["TC-0131", "EX-00394"] in [r["evidence"] for r in fail]
    assert {r["impact"] for r in result.reasons if r["rule"].startswith("LATEST_RUN")} == {
        "REVIEW_REQUIRED"}


def test_r26_10_is_blocked_and_every_reason_cites_rows():
    # W2-04 done-when: a decision for R26.10 with every reason traceable to rows.
    with get_engine().connect() as conn:
        result = assess(conn, "R26.10")
    assert result.decision == "BLOCKED"
    assert all(r["evidence"] for r in result.reasons)
    assert render(result).startswith("# Readiness: R26.10\n\n**Decision: BLOCKED**")
