"""W5-01: the evidence pack, the deterministic citation check, the judge, the record.

Fake LLM client only: no network, no key, no cost. A real run is `uv run ground --demo`.
"""

from datetime import date

from delivery_assurance.grounding import (
    Claim, EvidencePack, GroundedAnswer, check_citations)
from delivery_assurance.retrieval import Hit


def hit(chunk_id: str, body: str, status: str = "CURRENT", superseded_by: str | None = None) -> Hit:
    doc = chunk_id.split("§")[0]
    return Hit(chunk_id, doc, chunk_id.split("§")[-1], "title", "prose", 2, 2, body,
               "1.0", status, date(2026, 1, 1), superseded_by, 1.0)


PACK = EvidencePack(
    "What happens after a payment timeout?",
    (hit("DOC-02§2", "A gateway timeout does not prove that authorization failed."),
     hit("DOC-04§3", "Do not tell the user payment failed until reconciliation completes.")),
    "hybrid", 5, False)


def answer(*claims: tuple[str, list[int]], not_covered=()) -> GroundedAnswer:
    return GroundedAnswer(claims=[Claim(text=t, cites=c) for t, c in claims],
                          not_covered=list(not_covered))


def test_pack_numbers_map_to_chunk_ids():
    assert PACK.chunk_ids == ["DOC-02§2", "DOC-04§3"]
    assert PACK.hit(2).chunk_id == "DOC-04§3"
    assert not PACK.has(0) and not PACK.has(3)
    assert PACK.render().startswith("[1] DOC-02 v1.0 §2 p.2 [DOC-02§2]\nA gateway timeout")


def test_archived_hit_is_labelled_in_the_pack():
    old = EvidencePack("q", (hit("DOC-98§2", "Legacy retry.", "ARCHIVED", "DOC-01"),),
                       "hybrid", 5, True)
    assert "[DOC-98§2, ARCHIVED, superseded by DOC-01]" in old.render()


def test_cited_claims_pass_the_check():
    assert check_citations(answer(("A timeout isn't a failure.", [1]),
                                  ("Wait for reconciliation.", [1, 2])), PACK) == []


def test_uncited_claim_is_blocked():
    [p] = check_citations(answer(("Retry three times.", [])), PACK)
    assert (p.claim, p.problem) == (1, "NO_CITATION")


def test_citation_outside_the_pack_is_blocked():
    problems = check_citations(answer(("Fine.", [1]), ("Made up.", [2, 7]), ("Also.", [0])), PACK)
    assert [(p.claim, p.problem) for p in problems] == [(2, "NOT_IN_PACK"), (3, "NOT_IN_PACK")]


def test_all_not_covered_is_a_clean_answer():
    assert check_citations(answer(not_covered=["crypto refunds"]), PACK) == []
