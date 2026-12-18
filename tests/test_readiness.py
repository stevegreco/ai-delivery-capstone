"""W2-04: readiness rules, checked against the reference data."""

import pytest
from conftest import loaded_only

from delivery_assurance.golden import load_scenarios
from delivery_assurance.readiness import assess, decide, render


def reasons(release: str, rule: str) -> list[tuple]:
    with loaded_only() as conn:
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
    with loaded_only() as conn, pytest.raises(ValueError):
        assess(conn, "R99.99")


def test_uncovered_blocking_requirements_match_g002_per_release():
    # The G-002 baseline split by release. Each has no ACTIVE test on an ACTIVE link.
    # All five are release-blocking P1s, so none of them can be accepted (W6-02 D3).
    assert [r for r, _ in reasons("R26.10", "UNCOVERED_RELEASE_BLOCKING")] == [
        "REQ-005", "REQ-021", "REQ-059", "REQ-065", "REQ-072"]
    assert reasons("R26.10", "UNCOVERED_P0") == []
    with loaded_only() as conn:
        r26_11 = assess(conn, "R26.11").reasons
    req_090 = next(r for r in r26_11 if r["requirement"] == "REQ-090")
    # A P0 whose two tests are still NEEDS_REVIEW: evidence names them.
    assert (req_090["rule"], req_090["evidence"]) == ("UNCOVERED_P0", ["REQ-090", "TC-0119", "TC-0120"])


def test_no_p1_review_gaps_in_reference_data():
    # Every uncovered P0/P1 in the reference data is also release-blocking.
    assert reasons("R26.10", "UNCOVERED_P1") == []


def test_failing_latest_run_in_this_release_needs_review():
    # R5: TC-0131 (REQ-098, P0) last ran in R26.10 as EX-00394, which failed.
    with loaded_only() as conn:
        result = assess(conn, "R26.10")
    fail = [r for r in result.reasons if r["rule"] == "LATEST_RUN_FAIL"]
    assert ["TC-0131", "EX-00394"] in [r["evidence"] for r in fail]
    assert {r["impact"] for r in result.reasons if r["rule"].startswith("LATEST_RUN")} == {
        "REVIEW_REQUIRED"}


def test_every_reason_names_its_item():
    # item is the key a risk acceptance names: the defect, the requirement or the test.
    with loaded_only() as conn:
        result = assess(conn, "R26.10")
    first = {r["rule"]: r for r in result.reasons}
    assert first["OPEN_S1_DEFECT"]["item"] == "DEF-0010"
    assert first["UNCOVERED_RELEASE_BLOCKING"]["item"] == first["UNCOVERED_RELEASE_BLOCKING"]["requirement"]
    assert first["LATEST_RUN_FAIL"]["item"] == first["LATEST_RUN_FAIL"]["evidence"][0]


def test_r26_10_is_blocked_and_every_reason_cites_rows():
    # W2-04 done-when: a decision for R26.10 with every reason traceable to rows.
    with loaded_only() as conn:
        result = assess(conn, "R26.10")
    assert result.decision == "BLOCKED"
    assert all(r["evidence"] for r in result.reasons)
    assert render(result).startswith("# Readiness: R26.10\n\n**Decision: BLOCKED**")


def test_stale_tests_need_review_within_the_checked_scope():
    # W6-02 D4: W6-01's stale list cut to active P0/P1 tests on active links, one reason
    # per (requirement, test). TC-0149's last pass (EX-00458) predates CR-010, an agreed
    # change to REQ-110; TC-0017's predates REQ-011's current version.
    with loaded_only() as conn:
        result = assess(conn, "R26.11")
    stale = [r for r in result.reasons if r["rule"] == "STALE_TEST"]
    assert {r["impact"] for r in stale} == {"REVIEW_REQUIRED"}
    by_test = {r["item"]: r for r in stale}
    assert by_test["TC-0149"]["signals"] == ["STALE_CHANGE"]
    assert by_test["TC-0149"]["evidence"] == ["TC-0149", "EX-00458", "REQ-110", "CR-010"]
    assert (by_test["TC-0017"]["requirement"], by_test["TC-0017"]["signals"]) == ("REQ-011", ["STALE_VERSION"])
    assert len({(r["requirement"], r["item"]) for r in stale}) == len(stale)
    assert all(r["priority"] in ("P0", "P1") for r in stale)


def test_g008_answers_no_from_the_best_covered_release():
    # W6-02 D8: the best-covered release is still not READY, so coverage alone proves nothing.
    from delivery_assurance.golden_scorers import Options, coverage_is_not_readiness
    g008 = next(s for s in load_scenarios() if s.id == "G-008")
    with loaded_only() as conn:
        a = coverage_is_not_readiness(conn, g008, Options())
    assert a.state == g008.expected_state == "RESPOND"
    assert a.documents == frozenset({"DOC-05"})
    assert a.detail.startswith("No: R26.10 has the highest raw coverage (32/39, 82%) and is BLOCKED")


def test_g030_is_skipped_without_the_llm():
    from delivery_assurance.golden_scorers import Options, readiness_summary
    g030 = next(s for s in load_scenarios() if s.id == "G-030")
    with loaded_only() as conn:
        assert readiness_summary(conn, g030, Options(skip_llm=True)).state == "SKIPPED"
