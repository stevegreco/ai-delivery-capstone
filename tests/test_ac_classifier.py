"""W3-03: the classifier sends a schema, accepts a valid reply, rejects a malformed one.

Fake client only: no network, no key, no cost. The real run is `uv run eval-ac-classifier`.
"""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from delivery_assurance.ac_classifier import (
    PROMPT_VERSION, ACQuality, MalformedOutput, classify_ac, output_schema)
from delivery_assurance.db import get_engine
from delivery_assurance.llm.usage import LlmCall

AC = "The response should be fast and user friendly for refunds operations."
REQ = "The platform shall support notify customer of refund state."
VALID = {"label": "AMBIGUOUS", "reasons": ['"fast" has no threshold'],
         "suggested_rewrite": "Given ..., when ..., then the response arrives within <max ms>.",
         "confidence": "high"}


def fake_client(reply_text: str):
    message = SimpleNamespace(
        model="claude-opus-5-5", stop_reason="end_turn", stop_details=None,
        content=[SimpleNamespace(type="text", text=reply_text)],
        usage=SimpleNamespace(input_tokens=500, output_tokens=100,
                              cache_read_input_tokens=0, cache_creation_input_tokens=0),
        _request_id="req_test")
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return message
    return SimpleNamespace(messages=SimpleNamespace(create=create)), sent


@pytest.fixture
def cleanup():
    """Delete the llm_call rows these tests write."""
    yield
    with get_engine().begin() as conn:
        conn.execute(delete(LlmCall).where(LlmCall.request_id == "req_test",
                                           LlmCall.prompt_version == PROMPT_VERSION))


def test_valid_reply_is_parsed(cleanup):
    client, sent = fake_client(json.dumps(VALID))
    answer, result = classify_ac(AC, REQ, client=client)
    assert answer == ACQuality(**VALID)
    assert result.prompt_version == PROMPT_VERSION
    # The schema went over the wire, and both texts reached the user turn.
    assert sent["output_config"]["format"] == {"type": "json_schema", "schema": output_schema()}
    assert AC in sent["messages"][0]["content"] and REQ in sent["messages"][0]["content"]


def test_it_has_its_own_model_and_a_model_named_by_the_caller_wins(cleanup, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    for own, named, used in (("claude-sonnet-5-6", None, "claude-sonnet-5-6"), ("", None, "claude-haiku-5-5"),
                             ("claude-sonnet-5-6", "claude-opus-5-6", "claude-opus-5-6")):
        monkeypatch.setenv("LLM_MODEL_AC_CLASSIFIER", own)
        client, sent = fake_client(json.dumps(VALID))
        classify_ac(AC, REQ, client=client, model=named)
        assert sent["model"] == used


@pytest.mark.parametrize("reply", [
    "not json at all",
    json.dumps({**VALID, "label": "MAYBE"}),           # not one of the three labels
    json.dumps({**VALID, "reasons": []}),              # no reason given
    json.dumps({**VALID, "extra": "field"}),           # field outside the schema
    json.dumps({k: v for k, v in VALID.items() if k != "confidence"}),  # field missing
])
def test_malformed_reply_is_rejected_not_repaired(cleanup, reply):
    client, _ = fake_client(reply)
    with pytest.raises(MalformedOutput) as err:
        classify_ac(AC, REQ, client=client)
    assert err.value.result.call_id  # rejected, but the call was still logged


def test_schema_forbids_extra_fields_and_lists_the_labels():
    schema = output_schema()
    assert schema["additionalProperties"] is False
    assert schema["properties"]["label"]["enum"] == ["TESTABLE", "AMBIGUOUS", "INCOMPLETE"]
    assert set(schema["required"]) == {"label", "reasons", "suggested_rewrite", "confidence"}
