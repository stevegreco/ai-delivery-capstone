"""W5-02: candidate ACs. Fake data only: no network, no key, no cost.
A real run is `uv run gen-ac --demo`."""

from datetime import date

from delivery_assurance.ac_generation import ACDraft, Candidate, Target, check_numbers, numbers_in
from delivery_assurance.grounding import EvidencePack
from delivery_assurance.retrieval import Hit


def hit(chunk_id: str, body: str) -> Hit:
    return Hit(chunk_id, chunk_id.split("§")[0], "2", "title", "table", 2, 2, body,
               "1.0", "CURRENT", date(2026, 1, 1), None, 1.0)


PACK = EvidencePack("q", (hit("DOC-06-T1", "NFR: Checkout API p95 latency; Target: <= 800 ms"),
                          hit("DOC-04§4", "Interactive controls require accessible names.")),
                    "hybrid", 6, False)
TARGET = Target("REFERENCE", "AC-0044", "The response should be fast for checkout operations.",
                "APPROVED", "REQ-014", "Apply promotion eligibility - scenario 14",
                "The platform shall support scenario 14.")


def draft(*candidates: tuple[str, list[int]]) -> ACDraft:
    return ACDraft(candidates=[Candidate(given="a cart", when="the user applies a promotion",
                                         then=then, cites=cites) for then, cites in candidates],
                   open_questions=[])


def test_numbers_inside_placeholders_are_ignored():
    assert numbers_in("p95 within <max 2 retries> and 800 ms") == {"95", "800"}


def test_number_from_the_cited_passage_passes():
    assert check_numbers(draft(("the p95 latency is at most 800 ms", [1])), PACK, TARGET) == []


def test_number_from_the_requirement_passes():
    assert check_numbers(draft(("scenario 14 completes", [2])), PACK, TARGET) == []


def test_invented_number_is_blocked():
    [p] = check_numbers(draft(("the response arrives within 2 seconds", [1])), PACK, TARGET)
    assert (p.claim, p.problem) == (1, "UNSOURCED_NUMBER") and p.detail.startswith("2 ")


def test_number_must_be_in_the_passage_that_candidate_cites():
    # 800 is in the pack, but candidate 1 cites only [2]: it doesn't count.
    problems = check_numbers(draft(("the p95 latency is at most 800 ms", [2])), PACK, TARGET)
    assert [p.detail.split()[0] for p in problems] == ["800", "95"]


def test_placeholder_instead_of_a_number_passes():
    assert check_numbers(draft(("the page loads within <max load time in ms>", [2])),
                         PACK, TARGET) == []
