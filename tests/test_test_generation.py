"""W5-03: generated tests. Fake LLM: no network, no key, no cost. The whole-flow tests
use DATABASE_URL and delete what they write. A real run is `uv run gen-tests --demo`."""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select, text

from delivery_assurance.ac_generation import Target
from delivery_assurance.db import get_engine
from delivery_assurance.grounded_output import GroundedOutput
from delivery_assurance.grounding import EvidencePack
from delivery_assurance.llm.usage import LlmCall
from delivery_assurance.test_candidate import TestCandidate
from delivery_assurance.test_checks import check_test, one_step
from delivery_assurance.test_evidence import (Source, ac_source, build_test_pack, endpoint_sources,
                                              load_test_target, resolve, sample_source)
from delivery_assurance.test_generation import run_tests

TARGET = Target("REFERENCE", "AC-0091", "No duplicate business transaction is created.", "APPROVED",
                "REQ-030", "Authorize payment transaction - scenario 10", "The platform shall.")
PACK = EvidencePack("q", (
    ac_source(TARGET),
    Source("DOC-06-T1", "DOC-06", "Payment status p95 latency; Target: <= 500 ms", "doc"),
    Source("API-003", "API-003", "POST /api/v2/payments/authorize\nResponse codes: 200, 409",
           "endpoint", frozenset({200, 409}), "/api/v2/payments/authorize"),
    sample_source("payment_authorization_request")), "hybrid+api", 4, False)


def make(**changes) -> dict:
    return {"title": "Replay returns the existing payment", "test_type": "NEGATIVE",
            "preconditions": "an authorized payment exists", "steps": ["Submit the request twice"],
            "expected_result": "no second charge is created", "endpoint": None,
            "expected_status": None, "values": [], "cites": [1], **changes}


def value(v, source, cite=None, limit=None) -> dict:
    return {"name": "x", "value": v, "source": source, "cite": cite, "limit": limit}


def problems(**changes) -> list[str]:
    return [p.problem for p in check_test(1, make(**changes), PACK)]


def test_a_plain_test_passes_and_an_uncited_or_empty_one_does_not():
    assert problems() == []
    assert problems(cites=[]) == ["NO_CITATION"]
    assert problems(cites=[1, 9]) == ["NOT_IN_PACK"]
    assert problems(steps=[]) == ["INCOMPLETE"]


def test_invented_number_is_blocked_even_when_an_api_path_contains_that_digit():
    # "2" is in "/api/v2/..." but that names a version; it doesn't source "2 seconds".
    assert problems(expected_result="it answers within 2 seconds", cites=[1, 3]) == ["UNSOURCED_NUMBER"]


def test_stated_and_sample_values_must_be_in_the_source_they_name():
    assert problems(values=[value("500 ms", "STATED", 2)], cites=[1, 2]) == []
    assert problems(values=[value("300 ms", "STATED", 2)], cites=[1, 2]) == ["BAD_VALUE"]
    assert problems(values=[value("500 ms", "STATED", 2)], cites=[1]) == ["BAD_VALUE"]  # not cited
    assert problems(values=[value("149.9", "SAMPLE", 4)], cites=[1, 4]) == []
    assert problems(values=[value("500 ms", "SAMPLE", 2)], cites=[1, 2]) == ["BAD_VALUE"]


def test_derived_value_is_one_step_from_a_stated_limit():
    over = dict(expected_result="501 ms is reported as a miss", cites=[1, 2])
    assert problems(**over) == ["UNSOURCED_NUMBER"]                      # not declared
    assert problems(**over, values=[value("501 ms", "DERIVED", 2, "500 ms")]) == []
    assert "BAD_VALUE" in problems(**over, values=[value("501 ms", "DERIVED", 2, "502 ms")])
    assert "BAD_VALUE" in problems(values=[value("600 ms", "DERIVED", 2, "500 ms")], cites=[1, 2])
    assert one_step("0.81", "0.80") and one_step("499", "500") and not one_step("0.9", "0.80")


def test_placeholder_is_allowed_only_when_written_as_one():
    assert problems(expected_result="it stops after <max 3 retries>",
                    values=[value("<max 3 retries>", "PLACEHOLDER")]) == []
    assert problems(values=[value("three", "PLACEHOLDER")]) == ["BAD_VALUE"]


def test_endpoint_status_and_path_must_exist_in_the_spec():
    api = dict(endpoint="API-003", cites=[1, 3])
    assert problems(**api, expected_status=409) == []
    assert problems(**api, expected_status=418) == ["UNKNOWN_STATUS"]
    assert problems(endpoint="API-003", cites=[1]) == ["UNKNOWN_ENDPOINT"]
    assert problems(expected_status=200) == ["UNKNOWN_STATUS"]
    assert problems(**api, steps=["POST /api/v2/payments/authorize."]) == []
    assert problems(**api, steps=["POST /api/v2/payments/void"]) == ["UNKNOWN_ENDPOINT"]


# --- Evidence, against the reference data ------------------------------------------

def test_only_approved_acs_are_accepted():
    with get_engine().connect() as conn:
        with pytest.raises(ValueError, match="DRAFT"):
            load_test_target(conn, "AC-0065")
        assert load_test_target(conn, "AC-0091")[1] == "payments"


def test_pack_holds_the_ac_documents_endpoints_and_samples():
    with get_engine().connect() as conn:
        target, domain = load_test_target(conn, "AC-0091")
        pack = build_test_pack(conn, target, domain, focus="duplicate payment authorization")
        assert pack.chunk_ids[0] == "AC-0091" and len(set(pack.chunk_ids)) == len(pack.chunk_ids)
        assert {"DOC-02§2", "API-003", "API-004", "SAMPLE-payment_authorization_request"} <= set(pack.chunk_ids)
        assert resolve(conn, "REFERENCE", pack.chunk_ids) == {h.chunk_id: h.body for h in pack.hits}


def test_spec_file_and_endpoint_table_agree_on_codes():
    with get_engine().connect() as conn:
        rows = dict(conn.execute(text("SELECT external_id, response_codes FROM api_endpoint")).all())
        for s in endpoint_sources(conn, "REFERENCE", ids=list(rows)):
            assert s.status_codes == {int(c) for c in rows[s.chunk_id].split(",")}, s.chunk_id


# --- Whole flow, fake LLM ------------------------------------------------------------

REQUEST_ID = "req_test_test_generation"


def fake_client(*replies: dict):
    sent, queue = [], list(replies)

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
        calls = select(LlmCall.id).where(LlmCall.request_id == REQUEST_ID)
        outputs = select(GroundedOutput.id).where(GroundedOutput.answer_call_id.in_(calls))
        conn.execute(delete(TestCandidate).where(TestCandidate.grounded_output_id.in_(outputs)))
        conn.execute(delete(GroundedOutput).where(GroundedOutput.answer_call_id.in_(calls)))
        conn.execute(delete(LlmCall).where(LlmCall.request_id == REQUEST_ID))


def rows(output_id: int) -> list:
    with get_engine().connect() as conn:
        return conn.execute(select(TestCandidate).where(TestCandidate.grounded_output_id == output_id)
                            .order_by(TestCandidate.position)).all()


def test_tests_are_stored_with_checks_verdict_and_source_ids(cleanup):
    client, sent = fake_client(
        {"tests": [make(expected_result="it answers in 2 seconds"),
                   make(values=[value("500 ms", "STATED", 2)], cites=[1, 2])],
         "open_questions": ["When is 409 returned?"]},
        {"verdicts": [{"claim": 1, "verdict": "SUPPORTED", "reason": "stated in [1]"}]})
    run = run_tests(TARGET, PACK, focus="duplicates", client=client)
    assert len(sent) == 2 and "Request:\nduplicates" in sent[0]["messages"][0]["content"]
    assert "2 seconds" not in sent[1]["messages"][0]["content"]          # blocked: not judged
    blocked, ok = rows(run.output_id)
    assert (blocked.check_status, blocked.verdict) == ("BLOCKED", None)
    assert (ok.check_status, ok.status, ok.source_ac, ok.verdict["claim"]) == ("OK", "DRAFT", "AC-0091", 2)
    assert ok.cited_ids == ["AC-0091", "DOC-06-T1"] and ok.test_values[0]["cite"] == "DOC-06-T1"


def test_eval_runs_stay_out_of_the_review_queue(cleanup):
    client, _ = fake_client({"tests": [make()], "open_questions": []}, {"verdicts": []})
    [row] = rows(run_tests(TARGET, PACK, status="EVAL", client=client).output_id)
    assert (row.status, row.check_status) == ("EVAL", "FLAGGED")         # no verdict is not a pass


def test_malformed_reply_is_recorded_as_error(cleanup):
    client, _ = fake_client({"tests": "garbled"})
    run = run_tests(TARGET, PACK, client=client)
    assert rows(run.output_id) == [] and run.error.startswith("MalformedOutput")


def models_used(monkeypatch, own: str | None, **options) -> list[str]:
    """[drafting model, judge model] with LLM_MODEL on Haiku. Blank counts as unset, and
    unlike a deleted variable it isn't refilled from a developer's .env."""
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("LLM_MODEL_TEST_GENERATION", own or "")
    client, sent = fake_client({"tests": [make()], "open_questions": []}, {"verdicts": []})
    run_tests(TARGET, PACK, status="EVAL", client=client, **options)
    return [s["model"] for s in sent]


def test_drafting_has_its_own_model_and_the_judge_keeps_the_default(cleanup, monkeypatch):
    assert models_used(monkeypatch, "claude-sonnet-5-6") == ["claude-sonnet-5-6", "claude-haiku-5-5"]
    assert models_used(monkeypatch, None) == ["claude-haiku-5-5", "claude-haiku-5-5"]
    assert models_used(monkeypatch, "claude-sonnet-5-6", model=None) == ["claude-sonnet-5-6", "claude-haiku-5-5"]


def test_a_model_named_by_the_caller_beats_the_setting(cleanup, monkeypatch):
    # model-eval depends on this: the setting must not swap the model being measured.
    assert models_used(monkeypatch, "claude-sonnet-5-6", model="claude-opus-5-6",
                       judge_model="claude-haiku-5-5") == ["claude-opus-5-6", "claude-haiku-5-5"]
