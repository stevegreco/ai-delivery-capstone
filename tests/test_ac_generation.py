"""W5-02: candidate ACs. Fake data only: no network, no key, no cost.
A real run is `uv run gen-ac --demo`."""

from datetime import date

from delivery_assurance.ac_generation import (ACDraft, Candidate, Target, check_numbers, numbers_in,
                                             quality_queries)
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


def test_quality_words_add_searches_in_the_standards_vocabulary():
    assert quality_queries("The response should be fast and user friendly.") == [
        "response time and latency performance targets", "usability and accessibility acceptance"]
    assert quality_queries("Given valid preconditions, the outcome is completed.") == []
    assert quality_queries("A steadfast reviewer") == []   # whole words only


def test_numbers_inside_placeholders_are_ignored():
    assert numbers_in("p95 within <max 2 retries> and 800 ms",
                      strip_placeholders=True) == {"95", "800"}


def test_comparison_signs_in_source_text_are_not_placeholders():
    # The real DOC-06-T1 shape: "<= 800 ms ... >= 99.9%" must keep 800 and 500.
    body = "Target: <= 800 ms; Target: <= 500 ms; Target: >= 99.9% events"
    assert {"800", "500", "99.9"} <= numbers_in(body)
    assert {"800", "500"} <= numbers_in(body, strip_placeholders=True)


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


# --- whole flow, fake LLM -------------------------------------------------------

import json  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from sqlalchemy import delete, select  # noqa: E402

from delivery_assurance.ac_candidate import AcCandidate  # noqa: E402
from delivery_assurance.ac_generation import run_one  # noqa: E402
from delivery_assurance.db import get_engine  # noqa: E402
from delivery_assurance.grounded_output import GroundedOutput  # noqa: E402
from delivery_assurance.llm.usage import LlmCall  # noqa: E402

REQUEST_ID = "req_test_ac_generation"


def fake_client(*replies: dict):
    sent: list[dict] = []
    queue = list(replies)

    def create(**kwargs):
        sent.append(kwargs)
        return SimpleNamespace(
            model="claude-opus-5-5", stop_reason="end_turn", stop_details=None,
            content=[SimpleNamespace(type="text", text=json.dumps(queue.pop(0)))],
            usage=SimpleNamespace(input_tokens=800, output_tokens=200,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0),
            _request_id=REQUEST_ID)
    return SimpleNamespace(messages=SimpleNamespace(create=create)), sent


@pytest.fixture
def cleanup():
    yield
    with get_engine().begin() as conn:
        calls = conn.execute(select(LlmCall.id).where(LlmCall.request_id == REQUEST_ID)).scalars().all()
        outputs = conn.execute(select(GroundedOutput.id).where(
            GroundedOutput.answer_call_id.in_(calls))).scalars().all()
        conn.execute(delete(AcCandidate).where(AcCandidate.grounded_output_id.in_(outputs)))
        conn.execute(delete(GroundedOutput).where(GroundedOutput.id.in_(outputs)))
        conn.execute(delete(LlmCall).where(LlmCall.request_id == REQUEST_ID))


def cand(then: str, cites: list[int]) -> dict:
    return {"given": "a cart", "when": "the user applies a promotion", "then": then, "cites": cites}


TESTABLE = {"label": "TESTABLE", "reasons": ["800 ms is a threshold"],
            "suggested_rewrite": "", "confidence": "high"}


def rows(output_id: int) -> list:
    with get_engine().connect() as conn:
        return conn.execute(select(AcCandidate).where(AcCandidate.grounded_output_id == output_id)
                            .order_by(AcCandidate.position)).all()


def test_good_and_invented_candidates_are_stored_as_drafts(cleanup):
    client, sent = fake_client(
        {"candidates": [cand("the p95 latency is at most 800 ms", [1]),
                        cand("the response arrives within 2 seconds", [1])],
         "open_questions": ["What is the usability criterion?"]},
        {"verdicts": [{"claim": 1, "verdict": "SUPPORTED", "reason": "800 ms in [1]"}]},
        TESTABLE)
    run = run_one(TARGET, PACK, client=client)
    # generate + judge + one classifier call: the blocked candidate is neither judged nor rated
    assert len(sent) == 3 and run.output_id
    ok, blocked = rows(run.output_id)
    assert (ok.check_status, ok.classifier_label, ok.status) == ("OK", "TESTABLE", "DRAFT")
    assert ok.cited_chunk_ids == ["DOC-06-T1"] and ok.verdict["claim"] == 1
    assert (blocked.check_status, blocked.classifier_label) == ("BLOCKED", None)
    assert blocked.problems[0]["problem"] == "UNSOURCED_NUMBER"


def test_verdict_is_renumbered_to_the_candidate_position(cleanup):
    client, _ = fake_client(
        {"candidates": [cand("it is done", []), cand("controls have accessible names", [2])],
         "open_questions": []},
        {"verdicts": [{"claim": 1, "verdict": "PARTIAL", "reason": "promotion not in [2]"}]},
        TESTABLE)
    run = run_one(TARGET, PACK, client=client)
    blocked, flagged = rows(run.output_id)
    assert blocked.problems[0]["problem"] == "NO_CITATION"
    assert (flagged.check_status, flagged.verdict["claim"]) == ("FLAGGED", 2)


def test_malformed_generation_is_recorded_as_error(cleanup):
    client, sent = fake_client({"candidates": "garbled"})
    run = run_one(TARGET, PACK, client=client)
    assert run.draft is None and len(sent) == 1 and rows(run.output_id) == []
    with get_engine().connect() as conn:
        row = conn.execute(select(GroundedOutput).where(GroundedOutput.id == run.output_id)).one()
    assert row.status == "ERROR" and row.error.startswith("MalformedOutput")
