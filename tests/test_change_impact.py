"""W6-01: change impact and stale tests, checked against the reference data."""

from collections import Counter

from conftest import loaded_only
from sqlalchemy import text

from delivery_assurance.change_impact import (DOC07_SECTION, doc07_citations, doc07_conflicts,
                                              impacted_items, render, stale_tests)


def items(change: str, scope: str | None = None) -> dict[str, set[str]]:
    with loaded_only() as conn:
        rows = impacted_items(conn, [change])
    out: dict[str, set[str]] = {}
    for r in rows:
        if scope is None or r["scope"] == scope:
            out.setdefault(r["item_type"], set()).add(r["item_id"])
    return out


def test_every_change_appears():
    # A change is never dropped (D3: PROPOSED ones too).
    with loaded_only() as conn:
        rows = impacted_items(conn)
    assert len({r["change_id"] for r in rows}) == 45


def test_api_change_reaches_the_requirement_chain():
    # CR-011 changes REQ-036 (payments).
    direct = items("CR-011", "DIRECT")
    assert direct["REQUIREMENT"] == {"REQ-036"}
    assert direct["STORY"] == {"US-036"}
    assert direct["AC"] == {"AC-0111", "AC-0112", "AC-0113", "AC-0114"}
    assert direct["TEST"] == {"TC-0051", "TC-0052"}
    assert direct["DEFECT"] == {"DEF-0035"}
    assert len(direct["RUN"]) == 6


def test_api_change_widens_to_the_domain():
    # D6: endpoints and other same-domain tests are POSSIBLE, never DIRECT.
    possible = items("CR-011", "POSSIBLE")
    assert possible["ENDPOINT"] == {"API-003", "API-004"}
    assert "TC-0051" not in possible["TEST"]
    assert len(possible["TEST"]) > 20


def test_security_change_widens_to_endpoints_only():
    possible = items("CR-002", "POSSIBLE")   # SECURITY_CHANGE on REQ-079
    assert set(possible) == {"ENDPOINT"}


def test_nfr_change_does_not_widen():
    assert items("CR-001", "POSSIBLE") == {}


def test_what_if_covers_the_whole_domain():
    # D8: a hypothetical API change on checkout, for G-004.
    with loaded_only() as conn:
        rows = impacted_items(conn, what_if=("API_CHANGE", "checkout"))
    kinds = Counter((r["scope"], r["item_type"]) for r in rows)
    assert kinds[("DIRECT", "REQUIREMENT")] == 20
    assert kinds[("POSSIBLE", "ENDPOINT")] == 2
    assert {r["change_id"] for r in rows} == {"WHAT-IF"}


def actions(change: str) -> dict[tuple[str, str], str]:
    with loaded_only() as conn:
        return {(r["item_type"], r["item_id"]): r["action"] for r in impacted_items(conn, [change])}


def test_action_table_api_change():
    # D5: API changes regenerate ACs and tests; widened items are revalidated; runs get none.
    a = actions("CR-011")
    assert a[("AC", "AC-0111")] == a[("TEST", "TC-0051")] == "REGENERATE"
    assert a[("ENDPOINT", "API-003")] == "REVALIDATE"
    assert a[("DEFECT", "DEF-0035")] == "NO_ACTION"        # CLOSED: evidence only
    assert {v for (k, _), v in a.items() if k == "RUN"} == {"NO_ACTION"}


def test_rule_change_needs_a_new_test():
    a = actions("CR-007")                                   # RULE_CHANGE on REQ-004
    assert a[("REQUIREMENT", "REQ-004")] == "NEW_TEST_REQUIRED"


def test_every_item_gets_an_action():
    with loaded_only() as conn:
        assert all(r["action"] for r in impacted_items(conn))


def test_proposed_changes_are_forecasts():
    with loaded_only() as conn:
        rows = impacted_items(conn, ["CR-002", "CR-001"])  # PROPOSED, APPROVED
    assert {(r["change_id"], r["forecast"]) for r in rows} == {("CR-002", True), ("CR-001", False)}


def test_doc07_disagrees_with_the_csv_on_three_of_four_changes():
    # D1: the CSV wins; Doc 07's table is reported row by row.
    with loaded_only() as conn:
        rows = doc07_conflicts(conn)
        t1 = conn.execute(text("SELECT body FROM doc_chunk WHERE chunk_id = 'DOC-07-T1'")).scalar()
    assert {r["change_id"]: r["agrees"] for r in rows} == {
        "CR-011": False, "CR-019": False, "CR-027": True, "CR-034": False}
    # The transcription in doc07_conflicts.sql must match the indexed table.
    assert all(r["change_id"] in t1 for r in rows)


def stale(release: str | None = None) -> dict[str, set[str]]:
    with loaded_only() as conn:
        rows = stale_tests(conn, release)
    out: dict[str, set[str]] = {}
    for r in rows:
        out.setdefault(r["rule"], set()).add(r["test"])
    return out


def test_stale_tests_two_signals():
    # D4: counts measured from the CSVs when the decision was taken.
    s = stale()
    assert (len(s["STALE_VERSION"]), len(s["STALE_CHANGE"])) == (42, 13)
    assert s["STALE_VERSION"] & s["STALE_CHANGE"] == {"TC-0072", "TC-0077"}


def test_stale_change_cites_the_change_and_the_run():
    with loaded_only() as conn:
        row = next(r for r in stale_tests(conn) if r["rule"] == "STALE_CHANGE" and r["test"] == "TC-0007")
    assert row["evidence"] == ["TC-0007", "EX-00018", "REQ-004", "CR-007"]


def test_proposed_changes_make_nothing_stale():
    # CR-002 (PROPOSED) is the only change on REQ-079.
    with loaded_only() as conn:
        rows = stale_tests(conn)
    assert not any("CR-002" in r["evidence"] for r in rows)


def test_stale_tests_by_release():
    s = stale("R27.01")
    assert (len(s["STALE_VERSION"]), len(s["STALE_CHANGE"])) == (20, 3)


def test_each_change_type_cites_its_doc07_section():
    # D2: retrieval must land every change on its type's section (API §2, rule §3, NFR §4).
    with loaded_only() as conn:
        changes = conn.execute(text(
            "SELECT DISTINCT change_type, change_description FROM requirement_change")).all()
        for change_type, description in changes:
            cites = doc07_citations(conn, change_type, description)
            if change_type in DOC07_SECTION:
                assert [c["chunk_id"] for c in cites] == [f"DOC-07§{DOC07_SECTION[change_type]}"]
                assert cites[0]["type_specific"]
            else:
                assert [c["chunk_id"] for c in cites] == ["DOC-07§1", "DOC-07§5"]
                assert not any(c["type_specific"] for c in cites)


def test_citations_never_use_the_conflicting_table():
    with loaded_only() as conn:
        cites = doc07_citations(conn, "NFR_CHANGE", "p95 target tightened")
    assert cites[0]["chunk_id"] != "DOC-07-T1"


def test_report_lists_impact_and_stale_tests_with_evidence():
    with loaded_only() as conn:
        report = render(conn, ["CR-007"])
    assert "### CR-007 · RULE_CHANGE · APPROVED" in report
    assert "DOC-07§3" in report and "| CONFLICT |" in report
    assert "| STALE_CHANGE | TC-0007 | REQ-004 |" in report and "EX-00018" in report


def test_what_if_report_says_no_csv_change_matches():
    with loaded_only() as conn:
        report = render(conn, what_if=("API_CHANGE", "checkout"))
    assert "No change in requirement_changes.csv is a API_CHANGE on checkout" in report
    assert "DOC-07§2" in report and "## Stale tests" not in report


def test_golden_g004_and_g028_pass():
    # D8: G-004 through the what-if, G-028 through the stale-test reasons. No LLM.
    from delivery_assurance.eval_golden import score
    from delivery_assurance.golden import load_scenarios
    from delivery_assurance.golden_scorers import Options, scorer_for

    goldens = {s.id: s for s in load_scenarios()}
    with loaded_only() as conn:
        rows = {g: score(goldens[g], scorer_for(goldens[g])(conn, goldens[g], Options(skip_llm=True)))
                for g in ("G-004", "G-028")}
    assert {g: r["status"] for g, r in rows.items()} == {"G-004": "PASS", "G-028": "PASS"}
    assert rows["G-004"]["doc_recall"] == rows["G-028"]["doc_recall"] == 1.0
