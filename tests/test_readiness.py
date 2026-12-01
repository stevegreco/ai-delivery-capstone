"""W2-04: readiness rules, checked against the reference data."""

import pytest

from delivery_assurance.db import get_engine
from delivery_assurance.readiness import assess, decide


def reasons(release: str, rule: str) -> list[tuple]:
    with get_engine().connect() as conn:
        result = assess(conn, release)
    return [(r["requirement"], r["evidence"][0]) for r in result.reasons if r["rule"] == rule]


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
