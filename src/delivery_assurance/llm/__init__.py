"""The LLM seam (ADR 0003). The rest of the project imports from here only.

    from delivery_assurance.llm import complete
    result = complete("ac-classifier@v1", instructions, ac_text)

What callers see is the project's own types below. Which provider answers is
an adapter detail: today that is Claude (claude.py), the only module allowed
to import `anthropic` (tests/test_llm.py enforces it).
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


from delivery_assurance.llm.claude import complete  # noqa: E402  (needs the types above)

__all__ = ["Attachment", "LLMResult", "LLMRefusal", "complete"]
