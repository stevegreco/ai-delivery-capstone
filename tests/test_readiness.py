"""W2-04: readiness rules, checked against the reference data."""

import pytest
from conftest import loaded_only
from sqlalchemy import text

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


def test_a_release_with_nothing_in_scope_needs_review():
    # W7-03 D7: every other rule reads in-scope requirements, so this used to come out READY.
    with loaded_only() as conn:
        conn.execute(text("""INSERT INTO release (project_id, external_id)
                             SELECT id, 'R99.01' FROM project WHERE key = 'REFERENCE'"""))
        result = assess(conn, "R99.01")
    assert result.decision == "REVIEW_REQUIRED"
    assert [(r["rule"], r["item"], r["evidence"]) for r in result.reasons] == [
        ("NO_SCOPE", "R99.01", ["R99.01"])]
    assert "NO_SCOPE | - | - |" in render(result)


def test_an_undated_pass_under_an_agreed_change_needs_review():
    # W7-03 D6: TC-0149's requirement has CR-010 agreed. With its passes undated, nothing shows
    # which came first, and comparing NULL dates would have dropped the reason silently.
    with loaded_only() as conn:
        conn.execute(text("""UPDATE test_execution SET executed_at = NULL WHERE test_case_id =
                             (SELECT id FROM test_case WHERE external_id = 'TC-0149')"""))
        result = assess(conn, "R26.11")
    [stale] = [r for r in result.reasons if r["rule"] == "STALE_TEST" and r["item"] == "TC-0149"]
    assert stale["signals"] == ["STALE_UNDATED"] and "CR-010" in stale["evidence"]


def test_undated_runs_sort_last_and_keep_their_outcome():
    # W7-03 D5: Postgres puts NULL first in DESC order, so an undated run would have won. A run
    # with no environment used to print "no run recorded" next to LATEST_RUN_FAIL.
    with loaded_only() as conn:
        test_id, run_release = conn.execute(text("""
            SELECT e.test_case_id, e.release_id FROM test_execution e JOIN release r ON r.id = e.release_id
            JOIN test_case t ON t.id = e.test_case_id JOIN requirement q ON q.id = t.requirement_id
            JOIN release_scope rs ON rs.requirement_id = q.id AND rs.release_id = r.id AND rs.in_scope
            JOIN trace_link l ON l.test_case_id = t.id AND l.requirement_id = q.id
            WHERE r.external_id = 'R26.10' AND q.priority IN ('P0', 'P1') AND t.status = 'ACTIVE'
            ORDER BY e.id LIMIT 1""")).one()
        name = conn.execute(text("SELECT external_id FROM test_case WHERE id = :t"), {"t": test_id}).scalar_one()
        conn.execute(text("DELETE FROM test_execution WHERE test_case_id = :t"), {"t": test_id})
        add = text("""INSERT INTO test_execution (project_id, external_id, source_file_id, source_row,
                source_payload, test_case_id, release_id, executed_at, outcome)
            SELECT project_id, :id, source_file_id, source_row, source_payload, id, :r,
                   CAST(:at AS timestamptz), :o FROM test_case WHERE id = :t""")
        runs = [{"id": "EX-A", "at": "2026-10-01", "o": "FAIL"}, {"id": "EX-Z", "at": None, "o": "PASS"}]
        conn.execute(add, [{**r, "t": test_id, "r": run_release} for r in runs])
        reasons = [r for r in assess(conn, "R26.10").reasons
                   if r["item"] == name and r["rule"].startswith("LATEST_RUN")]
    assert {r["rule"] for r in reasons} == {"LATEST_RUN_FAIL"}
    assert "FAIL (environment not given, build ?)" in reasons[0]["detail"]


def stale_signals(change_sql: str) -> dict:
    """TC-0149's stale reason in R26.11 after a change to the data; {} when there is none."""
    with loaded_only() as conn:
        for statement in change_sql.split(";"):
            conn.execute(text(statement))
        found = [r for r in assess(conn, "R26.11").reasons
                 if r["rule"] == "STALE_TEST" and r["item"] == "TC-0149"]
    return found[0] if found else {}


UNDATED_PASS = """UPDATE test_execution SET executed_at = NULL
    WHERE test_case_id = (SELECT id FROM test_case WHERE external_id = 'TC-0149')"""
NO_CHANGE = """DELETE FROM requirement_change
    WHERE requirement_id = (SELECT id FROM requirement WHERE external_id = 'REQ-110')"""
UNDATED_CHANGE = """INSERT INTO requirement_change (project_id, external_id, source_file_id, source_row,
        source_payload, requirement_id, change_type, target_release_id, status)
    SELECT project_id, 'CR-X', source_file_id, 9999, source_payload, requirement_id, change_type,
           target_release_id, 'APPROVED' FROM requirement_change WHERE external_id = 'CR-010'"""


def test_a_dated_pass_under_an_undated_change_needs_review():
    stale = stale_signals("UPDATE requirement_change SET requested_date = NULL WHERE external_id = 'CR-010'")
    assert stale["signals"] == ["STALE_UNDATED"] and stale["evidence"][-1] == "CR-010"


def test_an_undated_change_does_not_hide_a_dated_one():
    # PR #57 review: NULL sorts first in DESC order, so CR-X replaced the proven STALE_CHANGE.
    stale = stale_signals(UNDATED_CHANGE)
    assert stale["signals"] == ["STALE_CHANGE", "STALE_UNDATED"]
    assert {"CR-010", "CR-X"} <= set(stale["evidence"])
    # The mirror: a dated change from before the PASS must not hide the undated one.
    stale = stale_signals(UNDATED_CHANGE + "; UPDATE requirement_change SET requested_date = '2020-01-01' "
                          "WHERE external_id = 'CR-010'")
    assert stale["signals"] == ["STALE_UNDATED"] and stale["evidence"][-1] == "CR-X"


def test_an_undated_pass_on_a_dated_version_needs_review():
    # PR #57 review: with no change on REQ-110, this raised nothing at all.
    stale = stale_signals(f"{NO_CHANGE}; {UNDATED_PASS}")
    assert stale["signals"] == ["STALE_UNDATED"] and "effective 2026-07-02" in stale["detail"]
    assert stale["evidence"][-1] == "REQ-110"
    # Nothing dated to compare with: nothing to doubt.
    assert stale_signals(f"{NO_CHANGE}; {UNDATED_PASS}; UPDATE requirement SET effective_date = NULL "
                         "WHERE external_id = 'REQ-110'") == {}
