"""Claude adapter (ADR 0003): the ONLY module in the project that imports `anthropic`.

One call = build the request, time it, turn the response into an LLMResult,
write one llm_call row. Nothing Claude-shaped leaves this file.
"""

import base64
import os
import time
from collections.abc import Sequence
from decimal import Decimal

import anthropic
from dotenv import load_dotenv
from sqlalchemy import Engine

from delivery_assurance.db import get_engine
from delivery_assurance.llm import (Attachment, History, LLMRefusal, LLMResult, MalformedOutput, ToolCall,
                                    ToolSpec, ToolTurn)
from delivery_assurance.llm.usage import prompt_hash, record

PROVIDER = "anthropic"
DEFAULT_MODEL = "claude-haiku-5-5"  # W6-03: start cheap, move a task up only on evidence
DEFAULT_MAX_TOKENS = 16000  # non-streaming ceiling; thinking tokens count against it

# US dollars per million tokens: (input, output, cache read, cache write).
# Anthropic list prices, checked 2026-12-22. Cache write = 1.25 x input (5-minute cache).
# Output tokens include thinking tokens, which are billed as output.
# A model missing here still works; its cost is logged as NULL. Opus 5.5 and Sonnet 5.5 stay
# so that older results can be reproduced.
Prices = tuple[Decimal, Decimal, Decimal, Decimal]
PRICES_PER_MTOK: dict[str, Prices] = {
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50"), Decimal("0.01"), Decimal("0.125")),
    "claude-sonnet-5-6": (Decimal("2.00"), Decimal("10.00"), Decimal("0.10"), Decimal("2.50")),
    "claude-opus-5-6": (Decimal("4.00"), Decimal("20.00"), Decimal("0.20"), Decimal("5.00")),
    "claude-opus-5-5": (Decimal("4.00"), Decimal("20.00"), Decimal("0.20"), Decimal("5.00")),
    "claude-sonnet-5-5": (Decimal("2.00"), Decimal("10.00"), Decimal("0.10"), Decimal("2.50")),
}
# Haiku 5.5 costs 5x as much when the whole prompt, cached tokens included, is over 100K tokens.
LONG_PROMPT_TOKENS = 100_000
LONG_PROMPT_PRICES: dict[str, Prices] = {
    "claude-haiku-5-5": (Decimal("0.50"), Decimal("2.50"), Decimal("0.05"), Decimal("0.625")),
}


def default_model() -> str:
    load_dotenv()
    return os.environ.get("LLM_MODEL") or DEFAULT_MODEL


def model_for(task: str) -> str:
    """The model for one task (ADR 0007): LLM_MODEL_<TASK> if set, else the default model.
    model_for("test-generation") reads LLM_MODEL_TEST_GENERATION."""
    load_dotenv()
    return os.environ.get(f"LLM_MODEL_{task.upper().replace('-', '_')}") or default_model()


def estimate_cost(model: str, input_tokens: int, output_tokens: int,
                  cache_read: int, cache_write: int) -> Decimal | None:
    prices = PRICES_PER_MTOK.get(model)
    if input_tokens + cache_read + cache_write > LONG_PROMPT_TOKENS:
        prices = LONG_PROMPT_PRICES.get(model, prices)
    if prices is None:
        return None
    counts = (input_tokens, output_tokens, cache_read, cache_write)
    return sum((n * p for n, p in zip(counts, prices)), Decimal(0)) / 1_000_000


def to_block(attachment: Attachment) -> dict:
    """Project Attachment -> Claude content block (image or PDF document)."""
    kind = "document" if attachment.media_type == "application/pdf" else "image"
    if kind == "image" and not attachment.media_type.startswith("image/"):
        raise ValueError(f"unsupported attachment type {attachment.media_type!r}")
    return {"type": kind, "source": {
        "type": "base64", "media_type": attachment.media_type,
        "data": base64.standard_b64encode(attachment.data).decode("ascii")}}


def user_content(user_input: str, attachments: Sequence[Attachment]) -> str | list[dict]:
    """Plain text stays a string; with attachments, files go first, then the text."""
    if not attachments:
        return user_input
    return [*(to_block(a) for a in attachments), {"type": "text", "text": user_input}]


def cached_system(instructions: str) -> list[dict]:
    """The system prompt, marked as the end of the cacheable prefix (W7-01).

    Claude stores everything up to the marker for 5 minutes; a later call with an
    identical prefix reads it at 5-10% of the input price. The marker sits here, not on
    the user message, because the input differs on every call: caching it would pay
    the 25% write surcharge for text nobody reads back. A prefix under the model's
    minimum (512 tokens on the 5.5 and 5.6 models) is silently not cached, at no extra cost.
    """
    return [{"type": "text", "text": instructions, "cache_control": {"type": "ephemeral"}}]


def complete(prompt_version: str, instructions: str, user_input: str, *,
             attachments: Sequence[Attachment] = (),
             model: str | None = None, effort: str | None = None,
             max_tokens: int = DEFAULT_MAX_TOKENS,
             output_schema: dict | None = None,
             client: anthropic.Anthropic | None = None,
             engine: Engine | None = None) -> LLMResult:
    """Send one request to Claude and log it.

    instructions: the system prompt, i.e. the prompt you version.
    user_input:   the data for this call (e.g. one AC's text).
    attachments:  files sent with user_input, e.g. a figure image (W4-01).
    output_schema: a JSON Schema (plain dict) the reply must match (W3-03). Claude's
                  structured-output mode constrains generation to it; the caller still
                  validates result.text, because "constrained" is the provider's promise.
    client/engine are injectable so tests can run without network or a real key.
    """
    request: dict = {"messages": [{"role": "user", "content": user_content(user_input, attachments)}]}
    if output_schema is not None:
        request["output_config"] = {"format": {"type": "json_schema", "schema": output_schema}}
    return send(prompt_version, instructions, request, model=model, effort=effort,
                max_tokens=max_tokens, client=client, engine=engine)[0]


def to_tool(spec: ToolSpec) -> dict:
    """strict: the arguments of a finished call always match the schema."""
    return {"name": spec.name, "description": spec.description, "strict": True,
            "input_schema": spec.parameters}


def to_messages(history: History) -> list[dict]:
    """Project history -> Claude messages. Model turns go back exactly as they came: they hold
    thinking blocks, which Claude rejects if they are edited or moved."""
    messages = []
    for item in history:
        if isinstance(item, str):
            messages.append({"role": "user", "content": item})
        elif isinstance(item, ToolTurn):
            messages.append({"role": "assistant", "content": item.provider_content})
        else:
            messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": o.call_id, "content": o.text,
                 "is_error": o.is_error} for o in item]})
    return messages


def converse(prompt_version: str, instructions: str, history: History, tools: Sequence[ToolSpec], *,
             model: str | None = None, effort: str | None = None,
             max_tokens: int = DEFAULT_MAX_TOKENS,
             client: anthropic.Anthropic | None = None,
             engine: Engine | None = None) -> ToolTurn:
    """One turn of a tool-calling conversation (W8-04), logged like any other call.

    It runs no tool and doesn't loop: the caller appends the turn and its outputs to history and
    calls again. At most one tool call per turn, so an approval always concerns one thing.
    The history is only ever appended to, so each turn reads the previous ones from the cache.
    """
    request = {"messages": to_messages(history), "tools": [to_tool(t) for t in tools],
               "tool_choice": {"type": "auto", "disable_parallel_tool_use": True},
               "cache_control": {"type": "ephemeral"}}
    result, response = send(prompt_version, instructions, request, model=model, effort=effort,
                            max_tokens=max_tokens, client=client, engine=engine)
    calls = tuple(ToolCall(b.id, b.name, dict(b.input)) for b in response.content
                  if b.type == "tool_use") if response.stop_reason == "tool_use" else ()
    # Plain data, as the SDK would send it back, so a waiting run can be saved and resumed (W8-15).
    return ToolTurn(result, calls, [b.to_dict(mode="json") for b in response.content])


def send(prompt_version: str, instructions: str, request: dict, *, model: str | None,
         effort: str | None, max_tokens: int, client: anthropic.Anthropic | None,
         engine: Engine | None) -> tuple[LLMResult, anthropic.types.Message]:
    """What every call shares: defaults, timing, the llm_call row, and the stops that raise."""
    load_dotenv()
    model = model or default_model()
    effort = effort or os.environ.get("LLM_EFFORT", "medium")
    client = client or anthropic.Anthropic()

    # Current models always think adaptively; `effort` is how hard. No temperature.
    request = {**request, "output_config": {"effort": effort, **request.get("output_config", {})}}
    started = time.perf_counter()
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=cached_system(instructions),
        **request,
    )
    latency_ms = round((time.perf_counter() - started) * 1000)

    usage = response.usage
    cache_read = usage.cache_read_input_tokens or 0
    cache_write = usage.cache_creation_input_tokens or 0
    fields = dict(
        provider=PROVIDER, model=response.model, effort=effort,
        prompt_version=prompt_version, prompt_hash=prompt_hash(instructions),
        input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
        cache_read_tokens=cache_read, cache_write_tokens=cache_write,
        latency_ms=latency_ms,
        cost_usd=estimate_cost(response.model, usage.input_tokens, usage.output_tokens,
                               cache_read, cache_write),
        stop_reason=response.stop_reason,
        request_id=getattr(response, "_request_id", None),
    )
    with (engine or get_engine()).begin() as conn:
        call_id = record(conn, **fields)

    result = LLMResult(
        text="".join(b.text for b in response.content if b.type == "text"),
        model=fields["model"], stop_reason=fields["stop_reason"],
        input_tokens=fields["input_tokens"], output_tokens=fields["output_tokens"],
        cache_read_tokens=cache_read, cache_write_tokens=cache_write,
        latency_ms=latency_ms, cost_usd=fields["cost_usd"],
        prompt_version=prompt_version, prompt_hash=fields["prompt_hash"], call_id=call_id,
    )
    if response.stop_reason == "refusal":
        details = getattr(response, "stop_details", None)
        raise LLMRefusal(result, getattr(details, "category", None))
    if response.stop_reason == "schema_enforcement_failed":  # the 5.6 models: don't use the text
        raise MalformedOutput(result, ValueError("the model could not match the output schema"))
    return result, response
