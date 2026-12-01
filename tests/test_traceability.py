"""W2-03: traceability queries, checked against the reference data."""

from delivery_assurance.db import get_engine
from delivery_assurance.traceability import requirement_chain, requirement_evidence


def chain(requirement: str) -> list[tuple]:
    with get_engine().connect() as conn:
        rows = requirement_chain(conn, requirement)
    return [(r["ac"], r["ac_status"], r["test"], r["test_status"]) for r in rows]


def test_req_001_chain_has_each_ac_and_its_test():
    assert chain("REQ-001") == [
        ("AC-0001", "APPROVED", "TC-0001", "ACTIVE"),
        ("AC-0002", "DRAFT", "TC-0002", "ACTIVE"),
    ]


def test_ac_without_a_test_still_appears():
    # REQ-013 (G-011): two DRAFT ACs, no tests. Both ACs must show, with no test.
    assert chain("REQ-013") == [
        ("AC-0040", "DRAFT", None, None),
        ("AC-0041", "DRAFT", None, None),
    ]


def test_unknown_requirement_returns_nothing():
    assert chain("REQ-999") == []


def evidence(requirement: str) -> list[tuple]:
    with get_engine().connect() as conn:
        rows = requirement_evidence(conn, requirement)
    return [(r["test"], r["run_count"], r["latest_outcome"], r["defects"]) for r in rows]


def test_evidence_lists_runs_and_defects_per_test():
    # REQ-009 (G-007): the latest run passed, but an S1 defect is still open.
    # Evidence shows both; deciding what that means is W2-04's job.
    assert evidence("REQ-009") == [
        ("TC-0014", 3, "PASS", "DEF-0010 S1 OPEN"),
        ("TC-0015", 3, "PASS", None),
    ]


def test_evidence_is_empty_when_no_test_is_linked():
    assert evidence("REQ-013") == []
