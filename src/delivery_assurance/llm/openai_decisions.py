"""OpenAI Decisions adapter (ADR 0003): the ONLY module in the project that imports `openai`.

One call = one `choice` question about one input, logged as one llm_call row,
returned as an LLMDecision. Nothing OpenAI-shaped leaves this file.

Why a separate entry point instead of complete(): a decision call generates no
text. It returns a label plus a probability for every label, which is what
"how sure is it?" needs and what a sampled text reply can't give.
"""

import json
import os
import time
from collections.abc import Mapping
from decimal import Decimal

import openai
from dotenv import load_dotenv
from sqlalchemy import Engine

from delivery_assurance.db import get_engine
from delivery_assurance.llm import LLMDecision
from delivery_assurance.llm.usage import prompt_hash, record

PROVIDER = "openai"
DEFAULT_MODEL = "gpt-6-luna"  # the only model the Decisions API supports (2026-12-04)

# US dollars per million tokens: (uncached input, output, cache read, cache write).
# OpenAI list prices, checked 2026-12-04. The Decisions guide says output tokens are
# not charged; the pricing table lists $0.50. We log the table price (conservative).
PRICES_PER_MTOK: dict[str, tuple[Decimal, Decimal, Decimal, Decimal]] = {
    "gpt-6-luna": (Decimal("0.10"), Decimal("0.50"), Decimal("0.01"), Decimal("0.125")),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int,
                  cache_read: int, cache_write: int) -> Decimal | None:
    prices = PRICES_PER_MTOK.get(model)
    if prices is None:
        return None
    counts = (input_tokens, output_tokens, cache_read, cache_write)
    return sum((n * p for n, p in zip(counts, prices)), Decimal(0)) / 1_000_000


def decision_hash(question: str, choices: Mapping[str, str]) -> str:
    """The choices are part of the prompt (the guide: a label's name can change
    results), so the fingerprint covers the question AND every label + description."""
    return prompt_hash(question + "\n" + json.dumps(dict(choices), sort_keys=True))


def decide(prompt_version: str, question: str, user_input: str, choices: Mapping[str, str], *,
           model: str | None = None,
           client: openai.OpenAI | None = None,
           engine: Engine | None = None) -> LLMDecision:
    """Ask one multiple-choice question about user_input and log it.

    question: what to decide (the prompt you version).
    choices:  label -> description of when to pick it. 2 to 255 labels.
    client/engine are injectable so tests run without network or a real key.
    The key comes from OPENAI_API_KEY (the SDK's own default).
    """
    load_dotenv()
    model = model or os.environ.get("DECISION_MODEL", DEFAULT_MODEL)
    client = client or openai.OpenAI()

    started = time.perf_counter()
    response = client.decisions.create(
        model=model,
        input=user_input,
        questions=[{"type": "choice", "name": "label", "instructions": question,
                    "choices": [{"value": k, "description": v} for k, v in choices.items()]}],
    )
    latency_ms = round((time.perf_counter() - started) * 1000)

    # OpenAI counts cached and cache-write tokens INSIDE input_tokens; the llm_call
    # table (like Anthropic) keeps them apart, so subtract to get the uncached part.
    usage = response.usage
    cache_read = usage.input_tokens_details.cached_tokens
    cache_write = usage.input_tokens_details.cache_write_tokens
    uncached = usage.input_tokens - cache_read - cache_write
    answer = response.answers[0]
    refused = answer.type == "refusal"
    fields = dict(
        provider=PROVIDER, model=response.model, effort=None,
        prompt_version=prompt_version, prompt_hash=decision_hash(question, choices),
        input_tokens=uncached, output_tokens=usage.output_tokens,
        cache_read_tokens=cache_read, cache_write_tokens=cache_write,
        latency_ms=latency_ms,
        cost_usd=estimate_cost(response.model, uncached, usage.output_tokens,
                               cache_read, cache_write),
        stop_reason="refusal" if refused else answer.type,
        request_id=getattr(response, "_request_id", None),
    )
    with (engine or get_engine()).begin() as conn:
        call_id = record(conn, **fields)

    return LLMDecision(
        choice=None if refused else str(answer.choice),
        confidence=None if refused else answer.confidence,
        probabilities={} if refused else {str(p.value): p.probability for p in answer.probabilities},
        refused=refused,
        model=fields["model"], input_tokens=uncached, output_tokens=usage.output_tokens,
        cache_read_tokens=cache_read, cache_write_tokens=cache_write,
        latency_ms=latency_ms, cost_usd=fields["cost_usd"],
        prompt_version=prompt_version, prompt_hash=fields["prompt_hash"], call_id=call_id,
    )
