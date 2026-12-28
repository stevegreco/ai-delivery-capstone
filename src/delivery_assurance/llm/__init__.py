"""The LLM seam (ADR 0003). The rest of the project imports from here only.

    from delivery_assurance.llm import complete
    result = complete("ac-classifier@v1", instructions, ac_text)

    from delivery_assurance.llm import decide
    decision = decide("ac-label-decisions@v1", question, ac_text, {"TESTABLE": "...", ...})

What callers see is the project's own types below. Which provider answers is
an adapter detail. complete() is Claude (claude.py, the only module allowed to
import `anthropic`); decide() is the OpenAI Decisions API (openai_decisions.py,
the only module allowed to import `openai`). tests/test_llm.py enforces both.
"""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str
    stop_reason: str | None
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    latency_ms: int
    cost_usd: Decimal | None  # None when the model has no entry in the price table
    prompt_version: str
    prompt_hash: str
    call_id: int  # id of the llm_call row this call wrote


@dataclass(frozen=True)
class Attachment:
    """A file sent with the prompt, e.g. a figure cropped from a PDF (W4-01).

    The project's own type: callers never build provider content blocks.
    media_type: "image/png", "image/jpeg", ... or "application/pdf".
    """
    media_type: str
    data: bytes


class LLMRefusal(RuntimeError):
    """The model declined the request. The call is still logged (it cost tokens)."""

    def __init__(self, result: LLMResult, category: str | None):
        super().__init__(f"model refused ({category or 'no category'}); llm_call id {result.call_id}")
        self.result = result
        self.category = category


class MalformedOutput(ValueError):
    """A reply didn't validate against the schema the caller asked for.

    The call is still logged (it cost tokens); result.call_id points at its row.
    error is the validation error (pydantic's ValidationError in practice).
    """

    def __init__(self, result: LLMResult, error: Exception):
        super().__init__(f"reply failed validation (llm_call id {result.call_id}): {error}")
        self.result = result
        self.error = error


@dataclass(frozen=True)
class LLMDecision:
    """One pick from a fixed set of labels, with how sure the model was.

    No text comes back: a decision call returns a label, not an explanation.
    probabilities: every label -> its probability (sums to ~1). A flat spread
    (0.55 / 0.45) marks a borderline case; that is the point of this call type.
    refused: the model declined this question; choice and confidence are None.
    """
    choice: str | None
    confidence: float | None
    probabilities: dict[str, float]
    refused: bool
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    latency_ms: int
    cost_usd: Decimal | None
    prompt_version: str
    prompt_hash: str
    call_id: int


@dataclass(frozen=True)
class ToolSpec:
    """A tool offered to the model (W8-04). parameters is a JSON Schema object."""
    name: str
    description: str
    parameters: dict


@dataclass(frozen=True)
class ToolCall:
    """A tool the model asked for. Asking runs nothing: the caller decides."""
    id: str
    name: str
    arguments: dict


@dataclass(frozen=True)
class ToolOutput:
    """The caller's answer to one ToolCall."""
    call_id: str
    text: str
    is_error: bool = False


@dataclass(frozen=True)
class ToolTurn:
    """One model reply in a tool-calling conversation.

    calls is empty unless the model stopped to use a tool, so a reply that was cut off never
    leaves half a call to run. provider_content is the adapter's own copy of the reply, as plain
    JSON data so it can be saved; it must go back unchanged on the next turn, and nothing outside
    the adapter reads it.
    """
    result: LLMResult
    calls: tuple[ToolCall, ...]
    provider_content: object


# What a conversation is made of: the user's text, model turns, and the outputs of a turn's calls.
History = list[str | ToolTurn | list[ToolOutput]]


def judge_options(answer_options: dict, judge_model: str | None) -> dict:
    """Options for a judge call (W6-03).

    With no judge_model, the judge runs like the answer. With one, it keeps the default
    effort too: when comparing answer models, nothing about the judge may change with them.
    """
    if not judge_model:
        return answer_options
    return {**{k: v for k, v in answer_options.items() if k != "effort"}, "model": judge_model}


from delivery_assurance.llm.claude import (PRICES_PER_MTOK, complete, converse, default_model,  # noqa: E402  (needs the types above)
                                           model_for)
from delivery_assurance.llm.openai_decisions import decide  # noqa: E402
from delivery_assurance.llm.usage import eval_run, trace  # noqa: E402

__all__ = ["Attachment", "History", "LLMDecision", "LLMResult", "LLMRefusal", "MalformedOutput",
           "PRICES_PER_MTOK", "ToolCall", "ToolOutput", "ToolSpec", "ToolTurn", "complete", "converse", "decide", "default_model", "eval_run", "judge_options", "model_for", "trace"]
