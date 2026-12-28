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



# --- W8-02 D7: G-006, G-027 and G-029 need their documents cited and their key facts stated ---

def ask(monkeypatch, scenario_id: str, claims: list[tuple[str, str]], verdict: str = "SUPPORTED"):
    """Score a crafted answer: (claim text, the document it cites)."""
    from types import SimpleNamespace

    from delivery_assurance import golden_scorers as gs
    from delivery_assurance.grounding import Claim, GroundedAnswer, Verdict
    docs = sorted({d for _, d in claims})
    pack = SimpleNamespace(hits=[SimpleNamespace(document_id=d) for d in docs],
                           hit=lambda n: SimpleNamespace(document_id=docs[n - 1]))
    answer = GroundedAnswer(claims=[Claim(text=t, cites=[docs.index(d) + 1]) for t, d in claims], not_covered=[])
    monkeypatch.setattr(gs, "build_pack", lambda *a, **k: pack)
    monkeypatch.setattr(gs, "ground", lambda *a, **k: SimpleNamespace(
        status="OK", output_id=1, answer=answer, answer_call=None, judge_call=None, error=None, problems=[],
        verdicts=[Verdict(claim=i, verdict=verdict, reason="r") for i in range(1, len(claims) + 1)]))
    s = next(s for s in load_scenarios() if s.id == scenario_id)
    a = gs.grounded_question(SimpleNamespace(engine=None), s, gs.Options())
    return score(s, a)["status"], a.detail


P95 = ("Checkout API p95 latency must be at most 800 ms.", "DOC-06")
TRAFFIC = ("Performance tests use a representative traffic mix.", "DOC-06")


def test_g006_must_give_the_p95_target_and_reject_averages(monkeypatch):
    good = [P95, TRAFFIC, ("Averages alone are not sufficient for release gates.", "DOC-06")]
    assert ask(monkeypatch, "G-006", good)[0] == "PASS"
    status, why = ask(monkeypatch, "G-006", [P95, TRAFFIC, ("Report the average latency.", "DOC-06")])
    assert status == "FAIL" and "averages are not enough" in why


def test_only_the_average_or_only_the_similar_passage_is_not_a_rejection(monkeypatch):
    status, why = ask(monkeypatch, "G-006", [P95, TRAFFIC, ("Rely on average latency alone.", "DOC-06")])
    assert status == "FAIL" and "averages are not enough" in why
    _, why = ask(monkeypatch, "G-029", [("Choose the most similar passage alone.", "DOC-05")])
    assert "similarity is not enough" in why


def test_a_fact_in_an_unsupported_claim_does_not_count(monkeypatch):
    good = [P95, TRAFFIC, ("Averages alone are not sufficient for release gates.", "DOC-06")]
    assert ask(monkeypatch, "G-006", good, verdict="UNSUPPORTED")[0] == "FAIL"


def test_g027_fails_and_names_the_document_it_never_cited(monkeypatch):
    claims = [("The idempotency key returns the existing transaction, not a duplicate.", "DOC-02"),
              ("Final state must be reconciled.", "DOC-01"),
              ("Test execution evidence shows the recovery.", "DOC-06")]
    status, why = ask(monkeypatch, "G-027", claims)
    assert status == "FAIL" and "no citation of DOC-05 (not retrieved)" in why and "doesn't state" not in why
    assert ask(monkeypatch, "G-027", [*claims, ("Release evidence includes execution results.", "DOC-05")])[0] == "PASS"


def test_every_golden_now_has_a_scorer():
    from delivery_assurance.golden_scorers import scorer_for
    assert all(scorer_for(s) for s in load_scenarios())
