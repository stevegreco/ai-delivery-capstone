"""W5-01: the evidence pack, the deterministic citation check, the judge, the record.

Fake LLM client only: no network, no key, no cost. A real run is `uv run ground --demo`.
"""

import json
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from delivery_assurance.db import get_engine
from delivery_assurance.grounding import (
    JUDGE_VERSION, Claim, EvidencePack, GroundedAnswer, check_citations, judge_input,
    judge_support)
from delivery_assurance.llm.usage import LlmCall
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


# --- fake LLM ------------------------------------------------------------------

def fake_client(*replies: dict):
    """Returns each reply in turn; records every request sent."""
    sent: list[dict] = []
    queue = list(replies)

    def create(**kwargs):
        sent.append(kwargs)
        return SimpleNamespace(
            model="claude-opus-5-5", stop_reason="end_turn", stop_details=None,
            content=[SimpleNamespace(type="text", text=json.dumps(queue.pop(0)))],
            usage=SimpleNamespace(input_tokens=800, output_tokens=200,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0),
            _request_id="req_test_grounding")
    return SimpleNamespace(messages=SimpleNamespace(create=create)), sent


@pytest.fixture
def cleanup():
    """Delete the llm_call rows these tests write."""
    yield
    with get_engine().begin() as conn:
        conn.execute(delete(LlmCall).where(LlmCall.request_id == "req_test_grounding"))


def test_judge_sees_only_the_cited_passages():
    text = judge_input(answer(("Wait for reconciliation.", [2])), PACK)
    assert "DOC-04§3" in text and "DOC-02§2" not in text


def test_judge_verdicts_come_back_in_claim_order(cleanup):
    client, sent = fake_client({"verdicts": [
        {"claim": 2, "verdict": "PARTIAL", "reason": "no retry count in the passage"},
        {"claim": 1, "verdict": "SUPPORTED", "reason": "stated in [1]"}]})
    verdicts, result = judge_support(answer(("A.", [1]), ("B.", [2])), PACK, client=client)
    assert [v.verdict for v in verdicts] == ["SUPPORTED", "PARTIAL"]
    assert result.prompt_version == JUDGE_VERSION
    assert sent[0]["output_config"]["format"]["type"] == "json_schema"


def test_a_skipped_claim_counts_as_unsupported(cleanup):
    client, _ = fake_client({"verdicts": [{"claim": 1, "verdict": "SUPPORTED", "reason": "ok"}]})
    verdicts, _ = judge_support(answer(("A.", [1]), ("B.", [2])), PACK, client=client)
    assert verdicts[1].verdict == "UNSUPPORTED"
