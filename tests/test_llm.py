"""W3-01 'done when', as tests: a call writes an llm_call row.

All tests but the last use a fake client: no network, no key, no cost.
The live test makes ONE real call (well under $0.01) and runs only when asked:
    RUN_LIVE_LLM=1 uv run pytest -m live
"""

import ast
import os
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from anthropic.types import ThinkingBlock, ToolUseBlock
from dotenv import load_dotenv
from sqlalchemy import delete, select

from delivery_assurance import models
from delivery_assurance.db import get_engine
from delivery_assurance.llm import (Attachment, LLMRefusal, MalformedOutput, ToolOutput, ToolSpec, complete,
                                    converse, eval_run, judge_options, trace)
from delivery_assurance.llm.claude import estimate_cost
from delivery_assurance.llm.usage import LlmCall, prompt_hash

SRC = Path(__file__).parents[1] / "src" / "delivery_assurance"
INSTRUCTIONS = "Reply with the single word OK."

# The live test's skip condition is checked at import, before complete() loads .env.
load_dotenv()


def fake_client(model="claude-opus-5-5", stop_reason="end_turn", category=None,
                cache_read=0, cache_write=None):
    """Something shaped like anthropic.Anthropic, returning a canned Message."""
    message = SimpleNamespace(
        model=model, stop_reason=stop_reason,
        stop_details=SimpleNamespace(category=category) if category else None,
        content=[SimpleNamespace(type="thinking", thinking=""),
                 SimpleNamespace(type="text", text="OK")],
        usage=SimpleNamespace(input_tokens=1000, output_tokens=200,
                              cache_read_input_tokens=cache_read,
                              cache_creation_input_tokens=cache_write),
        _request_id="req_test",
    )
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return message
    return SimpleNamespace(messages=SimpleNamespace(create=create)), sent


@pytest.fixture
def logged():
    """Yields a list to put call ids in; deletes those rows afterwards."""
    ids: list[int] = []
    yield ids
    with get_engine().begin() as conn:
        conn.execute(delete(LlmCall).where(LlmCall.id.in_(ids)))


def row(call_id: int) -> LlmCall:
    with get_engine().connect() as conn:
        return conn.execute(select(LlmCall).where(LlmCall.id == call_id)).one()


def test_a_call_writes_one_log_row(logged):
    client, sent = fake_client()
    result = complete("test@v1", INSTRUCTIONS, "ping", client=client, effort="low")
    logged.append(result.call_id)

    assert result.text == "OK"  # thinking block skipped, text kept
    r = row(result.call_id)
    assert (r.provider, r.model, r.effort, r.prompt_version) == (
        "anthropic", "claude-opus-5-5", "low", "test@v1")
    assert r.prompt_hash == prompt_hash(INSTRUCTIONS)
    assert (r.input_tokens, r.output_tokens, r.cache_write_tokens) == (1000, 200, 0)
    assert r.cost_usd == Decimal("0.008000")  # 1000 x $4/M + 200 x $20/M
    assert r.request_id == "req_test" and r.latency_ms >= 0
    # What went over the wire: instructions as system, input as the user turn, no temperature.
    assert sent["system"][0]["text"] == INSTRUCTIONS and "temperature" not in sent
    assert sent["output_config"] == {"effort": "low"}



def test_only_the_instructions_are_marked_for_caching(logged):
    """W7-01: one marker, at the end of the part that repeats. The input is never marked."""
    client, sent = fake_client()
    logged.append(complete("test@v1", INSTRUCTIONS, "ping", client=client).call_id)
    assert sent["system"] == [{"type": "text", "text": INSTRUCTIONS,
                               "cache_control": {"type": "ephemeral"}}]
    assert "cache_control" not in sent and sent["messages"][0]["content"] == "ping"


def test_cached_tokens_are_logged_and_priced(logged):
    client, _ = fake_client(cache_read=1000, cache_write=1000)
    result = complete("test@v1", INSTRUCTIONS, "ping", client=client)
    logged.append(result.call_id)
    r = row(result.call_id)
    assert (r.cache_read_tokens, r.cache_write_tokens) == (1000, 1000)
    assert r.cost_usd == Decimal("0.013200")  # 0.008 + 1000 x $0.20/M + 1000 x $5/M


def test_output_schema_is_sent_as_structured_output_format(logged):
    schema = {"type": "object", "properties": {"label": {"type": "string"}},
              "required": ["label"], "additionalProperties": False}
    client, sent = fake_client()
    result = complete("test@v1", INSTRUCTIONS, "ping", client=client, effort="low",
                      output_schema=schema)
    logged.append(result.call_id)
    assert sent["output_config"] == {
        "effort": "low", "format": {"type": "json_schema", "schema": schema}}

def test_attachments_go_before_the_text(logged):
    """W4-01: an image is sent as a base64 image block, followed by the prompt text."""
    client, sent = fake_client()
    png = Attachment("image/png", b"\x89PNG fake bytes")
    result = complete("test@v1", INSTRUCTIONS, "read this", attachments=[png], client=client)
    logged.append(result.call_id)
    image, text = sent["messages"][0]["content"]
    assert image == {"type": "image", "source": {
        "type": "base64", "media_type": "image/png", "data": "iVBORyBmYWtlIGJ5dGVz"}}
    assert text == {"type": "text", "text": "read this"}


def test_plain_text_input_stays_a_string(logged):
    client, sent = fake_client()
    logged.append(complete("test@v1", INSTRUCTIONS, "ping", client=client).call_id)
    assert sent["messages"][0]["content"] == "ping"


def test_refusal_is_logged_then_raised(logged):
    client, _ = fake_client(stop_reason="refusal", category="cyber")
    with pytest.raises(LLMRefusal) as caught:
        complete("test@v1", INSTRUCTIONS, "ping", client=client)
    logged.append(caught.value.result.call_id)
    assert caught.value.category == "cyber"
    assert row(caught.value.result.call_id).stop_reason == "refusal"


def test_unpriced_model_logs_null_cost(logged):
    client, _ = fake_client(model="claude-some-future-model")
    result = complete("test@v1", INSTRUCTIONS, "ping", client=client)
    logged.append(result.call_id)
    assert result.cost_usd is None and row(result.call_id).cost_usd is None


def test_cost_arithmetic():
    # One million of each token type on Opus 5.5 = 4 + 20 + 0.20 + 5.00
    assert estimate_cost("claude-opus-5-5", *[1_000_000] * 4) == Decimal("29.20")


def test_haiku_costs_more_over_100k_prompt_tokens():
    """The whole prompt counts, cached tokens too. $0.10/M in up to the limit, $0.50/M over it."""
    assert estimate_cost("claude-haiku-5-5", 100_000, 0, 0, 0) == Decimal("0.01")
    assert estimate_cost("claude-haiku-5-5", 50_000, 0, 50_001, 0) == (
        50_000 * Decimal("0.50") + 50_001 * Decimal("0.05")) / 1_000_000


def test_a_reply_that_missed_its_schema_is_logged_then_raised(logged):
    client, _ = fake_client(stop_reason="schema_enforcement_failed")
    with pytest.raises(MalformedOutput) as caught:
        complete("test@v1", INSTRUCTIONS, "ping", client=client)
    logged.append(caught.value.result.call_id)


def test_calls_in_one_trace_share_an_id(logged):
    client, _ = fake_client()

    def call():
        logged.append(complete("test@v1", INSTRUCTIONS, "ping", client=client).call_id)
        return row(logged[-1])
    with eval_run("test-run"), trace("outer"):
        a = call()
        with trace("inner"):        # joins the outer trace
            b = call()
    alone, alone2 = call(), call()
    assert a.trace_id == b.trace_id and (b.workflow, b.eval_run) == ("outer", "test-run")
    assert (alone.workflow, alone.eval_run) == (None, None)
    assert len({a.trace_id, alone.trace_id, alone2.trace_id}) == 3


def test_a_fixed_judge_ignores_the_answer_settings():
    answer = {"model": "claude-sonnet-5-6", "effort": "low"}
    assert judge_options(answer, None) == answer
    assert judge_options(answer, "claude-haiku-5-5") == {"model": "claude-haiku-5-5"}


SPEC = ToolSpec("look_up", "Look something up.", {"type": "object", "properties": {"id": {"type": "string"}},
                                                   "required": ["id"], "additionalProperties": False})


def tool_client(stop_reason="tool_use"):
    client, sent = fake_client(stop_reason=stop_reason)
    reply = client.messages.create()
    reply.content = [ThinkingBlock(type="thinking", thinking="", signature="sig"),
                     ToolUseBlock(type="tool_use", id="toolu_1", name="look_up", input={"id": "A"})]
    return client, sent, reply


def test_a_tool_conversation_sends_the_model_turn_back_unchanged(logged):
    client, sent, reply = tool_client()
    turn = converse("test@v1", INSTRUCTIONS, ["go"], [SPEC], client=client)
    logged.append(turn.result.call_id)
    assert [(c.id, c.name, c.arguments) for c in turn.calls] == [("toolu_1", "look_up", {"id": "A"})]
    assert sent["tools"][0]["strict"] and sent["tool_choice"]["disable_parallel_tool_use"]

    history = ["go", turn, [ToolOutput("toolu_1", "not found", is_error=True)]]
    logged.append(converse("test@v1", INSTRUCTIONS, history, [SPEC], client=client).result.call_id)
    user, assistant, output = sent["messages"]
    assert user == {"role": "user", "content": "go"}
    assert assistant["content"] == [                 # thinking block included, as plain data
        {"type": "thinking", "thinking": "", "signature": "sig"},
        {"type": "tool_use", "id": "toolu_1", "name": "look_up", "input": {"id": "A"}}]
    assert output["content"] == [{"type": "tool_result", "tool_use_id": "toolu_1",
                                  "content": "not found", "is_error": True}]


def test_a_reply_that_was_cut_off_leaves_no_call_to_run(logged):
    client, _, _ = tool_client(stop_reason="max_tokens")
    turn = converse("test@v1", INSTRUCTIONS, ["go"], [SPEC], client=client)
    logged.append(turn.result.call_id)
    assert turn.calls == () and turn.result.stop_reason == "max_tokens"


def test_only_the_adapter_imports_anthropic():
    """ADR 0003: provider isolation. Parses every module; no regex guessing."""
    offenders = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            if any(n.split(".")[0] == "anthropic" for n in names):
                offenders.append(path.relative_to(SRC).as_posix())
    assert set(offenders) == {"llm/claude.py"}


def test_usage_log_is_not_dropped_by_rebuild():
    """rebuild-db drops everything in models.Base; llm_call must not be in it."""
    assert "llm_call" not in models.Base.metadata.tables


@pytest.mark.live
@pytest.mark.skipif(not (os.environ.get("RUN_LIVE_LLM") and os.environ.get("ANTHROPIC_API_KEY")),
                    reason="live call: set RUN_LIVE_LLM=1 and ANTHROPIC_API_KEY")
def test_live_call_writes_a_row(logged):
    result = complete("smoke@v1", INSTRUCTIONS, "ping", effort="low", max_tokens=1024)
    logged.append(result.call_id)
    print(f"\n{result.model}: {result.text!r}, {result.input_tokens} in / "
          f"{result.output_tokens} out, {result.latency_ms} ms, ${result.cost_usd}")
    assert result.text.strip() and result.input_tokens > 0 and result.cost_usd > 0
