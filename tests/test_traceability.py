"""W2-03: traceability queries, checked against the reference data."""

from sqlalchemy import text

from delivery_assurance.db import get_engine
from delivery_assurance.traceability import (requirement_chain, requirement_evidence,
                                             requirement_gaps, trace_upstream, ac_gaps,
                                             test_hygiene)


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


def upstream(item: str) -> list[tuple]:
    with get_engine().connect() as conn:
        rows = trace_upstream(conn, item)
    return [(r["test"], r["ac"], r["requirement"], r["priority"], r["releases"]) for r in rows]


def test_test_traces_up_to_its_requirement_and_release():
    assert upstream("TC-0014") == [("TC-0014", "AC-0028", "REQ-009", "P0", "R26.10")]


def test_defect_traces_up_through_its_test():
    # G-007's open S1 defect lands on a P0 requirement in R26.10.
    assert upstream("DEF-0010") == upstream("TC-0014")


def test_unknown_item_returns_nothing():
    assert upstream("TC-9999") == []


def gaps(release: str | None = None) -> list[dict]:
    with get_engine().connect() as conn:
        return requirement_gaps(conn, release)


def test_blocking_gaps_match_the_g002_baseline():
    # G-002 (manual baseline): 8 release-blocking requirements have no ACTIVE test.
    blocking = sorted(r["requirement"] for r in gaps() if r["release_blocking"])
    assert blocking == ["REQ-005", "REQ-021", "REQ-059", "REQ-065",
                        "REQ-072", "REQ-074", "REQ-090", "REQ-117"]


def test_needs_review_tests_do_not_count_as_coverage():
    # REQ-005 has 2 linked tests, but neither is ACTIVE, so it is still a gap (D1).
    req_005 = next(r for r in gaps() if r["requirement"] == "REQ-005")
    assert (req_005["linked_tests"], req_005["active_tests"]) == (2, 0)


def test_release_filter():
    assert {r["release"] for r in gaps("R27.01")} == {"R27.01"}
    assert "REQ-013" in {r["requirement"] for r in gaps("R27.01")}


def ac_rows() -> dict[str, dict]:
    with get_engine().connect() as conn:
        return {r["ac"]: r for r in ac_gaps(conn)}


def test_ac_gaps_split_approved_from_draft():
    # D4: 276 APPROVED ACs, 192 with no active test; all 145 DRAFT ACs are NOT_READY.
    # Loaded ACs only: each approved AI AC (W5-04) adds a GAP until it has a test.
    with get_engine().connect() as conn:
        loaded = set(conn.execute(text(
            "SELECT external_id FROM acceptance_criterion WHERE origin = 'HUMAN'")).scalars())
    categories = [r["category"] for ac, r in ac_rows().items() if ac in loaded]
    assert (categories.count("GAP"), categories.count("NOT_READY")) == (192, 145)


def test_draft_ac_with_a_test_is_not_ready_not_a_gap():
    rows = ac_rows()
    assert (rows["AC-0002"]["category"], rows["AC-0002"]["active_tests"]) == ("NOT_READY", 1)
    assert "AC-0001" not in rows  # APPROVED and covered: not listed


def test_hygiene_finds_the_48_needs_review_tests_and_no_orphans():
    with get_engine().connect() as conn:
        rows = test_hygiene(conn)
    issues = [r["issue"] for r in rows]
    assert issues.count("ORPHAN") == 0  # every reference test has an ACTIVE link
    assert issues.count("NOT_ACTIVE_LINKED") == 48
    assert {r["test_status"] for r in rows} == {"NEEDS_REVIEW"}
