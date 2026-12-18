"""Scoring rules of the golden runner (W3-04, ADR 0006). No database, no LLM."""

from delivery_assurance.eval_golden import precision_recall, score
from delivery_assurance.golden import Answer, Scenario, load_scenarios


def scenario(state="GAP_IDENTIFIED", reqs=("REQ-013",), docs=()):
    return Scenario("G-X", "COVERAGE_GAP", "Assess coverage for REQ-013.", "", "", state,
                    frozenset(reqs), frozenset(docs))


def test_loads_all_thirty_goldens():
    assert len(load_scenarios()) == 30


def test_precision_recall():
    assert precision_recall(frozenset({"A", "B"}), frozenset({"A"})) == (0.5, 1.0)
    assert precision_recall(frozenset(), frozenset({"A"})) == (1.0, 0.0)


def test_pass_needs_state_and_exact_ids():
    assert score(scenario(), Answer("GAP_IDENTIFIED", frozenset({"REQ-013"})))["status"] == "PASS"
    assert score(scenario(), Answer("COVERED", frozenset({"REQ-013"})))["status"] == "FAIL"
    assert score(scenario(), Answer("GAP_IDENTIFIED", frozenset({"REQ-013", "REQ-014"})))["status"] == "FAIL"


def test_ids_not_scored_when_golden_lists_none():
    row = score(scenario(reqs=()), Answer("GAP_IDENTIFIED", frozenset({"REQ-999"})))
    assert row["status"] == "PASS" and row["req_recall"] is None


def test_document_recall_is_reported_not_gating():
    row = score(scenario(reqs=(), docs=("DOC-01", "DOC-98")),
                Answer("GAP_IDENTIFIED", documents=frozenset({"DOC-01"})))
    assert row["status"] == "PASS" and row["doc_recall"] == 0.5


def test_missing_scorer_skip_and_error():
    assert score(scenario(), None)["status"] == "NOT_IMPLEMENTED"
    assert score(scenario(), Answer("SKIPPED"))["status"] == "SKIPPED"
    assert score(scenario(), None, error="boom")["status"] == "ERROR"

