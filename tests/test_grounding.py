"""W5-01: the evidence pack, the deterministic citation check, the judge, the record.

Fake LLM client only: no network, no key, no cost. A real run is `uv run ground --demo`.
"""

import json
import re
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select

from delivery_assurance.db import get_engine
from delivery_assurance.grounding import (
    ANSWER_JUDGE_VERSION, ANSWER_VERSION, JUDGE_VERSION, QUESTION_RULE, Claim, EvidencePack, GroundedAnswer, check_citations, ground,
    judge_answer, judge_input, judge_support)
from delivery_assurance.grounded_output import GroundedOutput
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
        calls = conn.execute(select(LlmCall.id).where(
            LlmCall.request_id == "req_test_grounding")).scalars().all()
        conn.execute(delete(GroundedOutput).where(GroundedOutput.answer_call_id.in_(calls)))
        conn.execute(delete(LlmCall).where(LlmCall.request_id == "req_test_grounding"))


def test_judge_sees_only_the_cited_passages():
    text = judge_input(answer(("Wait for reconciliation.", [2])), PACK)
    assert "DOC-04§3" in text and "DOC-02§2" not in text


def test_every_paragraph_of_a_passage_stays_inside_its_tags():
    """Without tags, Haiku rejected true claims quoting DOC-02§2's second paragraph, 20 runs of 20."""
    body = "Requests need an idempotency key.\n\nA gateway timeout does not prove that authorization failed."
    pack = EvidencePack("q", (hit("DOC-02§2", body), hit("DOC-04§3", "Wait.")), "hybrid", 5, False)
    text = judge_input(answer(("A timeout proves nothing.", [1, 2]), ("Wait.", [2])), pack)
    passages = re.findall(r'<passage n="(\d+)" source="[^"]+">\n(.*?)\n</passage>', text, re.DOTALL)
    assert passages == [("1", body), ("2", "Wait."), ("2", "Wait.")]


def test_judge_sees_the_question_only_when_claims_answer_one():
    claims = answer(("No, it proves nothing.", [1]))
    assert judge_input(claims, PACK, "Did it fail?").startswith("Question the claims answer:\n<question>\nDid it fail?\n</question>\n\nClaim 1:")
    assert "Question" not in judge_input(claims, PACK)


def test_the_question_rule_never_goes_out_without_a_question(cleanup):
    """Drafted ACs answer no question, and the rule alone made Haiku accept a false "Yes"."""
    reply = {"verdicts": [{"claim": 1, "verdict": "SUPPORTED", "reason": "ok"}]}
    client, sent = fake_client(reply, reply)
    _, draft = judge_support(answer(("A.", [1])), PACK, client=client)
    _, answered = judge_answer(answer(("A.", [1])), PACK, client=client)
    assert QUESTION_RULE not in str(sent[0]["system"]) and "If a question is shown" not in str(sent[0]["system"])
    assert "If a question is shown" in str(sent[1]["system"]) and PACK.question in str(sent[1]["messages"])
    assert (draft.prompt_version, answered.prompt_version) == (JUDGE_VERSION, ANSWER_JUDGE_VERSION)
    with pytest.raises(ValueError, match="needs the question"):
        judge_answer(answer(("A.", [1])), replace(PACK, question="  "), client=client)
    assert len(sent) == 2   # refused before the call, so nothing was paid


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


def stored(output_id: int) -> GroundedOutput:
    with get_engine().connect() as conn:
        return conn.execute(select(GroundedOutput).where(GroundedOutput.id == output_id)).one()


def test_supported_answer_is_ok_and_traceable(cleanup):
    client, sent = fake_client(
        {"claims": [{"text": "A timeout is not a failure.", "cites": [1]}], "not_covered": []},
        {"verdicts": [{"claim": 1, "verdict": "SUPPORTED", "reason": "stated in [1]"}]})
    g = ground(PACK, client=client)
    assert g.status == "OK" and len(sent) == 2
    assert PACK.question in str(sent[1]["messages"])
    row = stored(g.output_id)
    assert row.chunk_ids == ["DOC-02§2", "DOC-04§3"]
    assert row.prompt_version == ANSWER_VERSION
    assert (row.answer_call_id, row.judge_call_id) == (g.answer_call.call_id, g.judge_call.call_id)
    assert row.answer["claims"][0]["cites"] == [1]


def test_unsupported_claim_is_flagged(cleanup):
    client, _ = fake_client(
        {"claims": [{"text": "Retry up to three times.", "cites": [1]}], "not_covered": []},
        {"verdicts": [{"claim": 1, "verdict": "UNSUPPORTED", "reason": "no retry count"}]})
    assert ground(PACK, client=client).status == "FLAGGED"


def test_blocked_answer_is_recorded_but_not_judged(cleanup):
    client, sent = fake_client(
        {"claims": [{"text": "Retry up to three times.", "cites": []}], "not_covered": []})
    g = ground(PACK, client=client)
    assert g.status == "BLOCKED" and len(sent) == 1
    row = stored(g.output_id)
    assert row.judge_call_id is None
    assert row.citation_problems[0]["problem"] == "NO_CITATION"


def test_nothing_covered_needs_no_judge(cleanup):
    client, sent = fake_client({"claims": [], "not_covered": ["crypto refund limits"]})
    g = ground(PACK, client=client)
    assert g.status == "OK" and len(sent) == 1


def test_malformed_answer_is_recorded_as_error(cleanup):
    client, sent = fake_client({"claims": "not a list"})
    g = ground(PACK, client=client)
    assert g.status == "ERROR" and g.answer is None and len(sent) == 1
    row = stored(g.output_id)
    assert row.answer is None and row.answer_call_id == g.answer_call.call_id
    assert row.error.startswith("MalformedOutput")


def test_malformed_judge_keeps_the_answer_and_both_calls(cleanup):
    client, _ = fake_client(
        {"claims": [{"text": "A timeout is not a failure.", "cites": [1]}], "not_covered": []},
        {"verdicts": "garbled"})
    g = ground(PACK, client=client)
    assert g.status == "ERROR" and g.answer is not None
    row = stored(g.output_id)
    assert row.judge_call_id == g.judge_call.call_id and row.answer["claims"]


def test_judge_sees_the_archived_label():
    old = EvidencePack("q", (hit("DOC-98§2", "Retry without reconciliation.", "ARCHIVED", "DOC-01"),),
                       "hybrid", 5, True)
    text = judge_input(answer(("Retry without reconciliation.", [1])), old)
    assert "ARCHIVED, superseded by DOC-01" in text


def test_judge_can_run_on_another_model(cleanup):
    client, sent = fake_client(
        {"claims": [{"text": "A timeout is not a failure.", "cites": [1]}], "not_covered": []},
        {"verdicts": [{"claim": 1, "verdict": "SUPPORTED", "reason": "stated in [1]"}]})
    ground(PACK, client=client, model="claude-opus-5-5", judge_model="claude-sonnet-5-5")
    assert [s["model"] for s in sent] == ["claude-opus-5-5", "claude-sonnet-5-5"]
