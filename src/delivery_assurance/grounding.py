"""Grounded answers with checked citations (W5-01).

    from delivery_assurance.grounding import build_pack
    pack = build_pack(conn, "What happens after a payment timeout?")

The flow (decisions made 2026-12-08, see the W5-01 walkthrough):

1. Pack     search() results, numbered [1]..[k]. Archived text stays out unless
            the caller passes include_archived (history questions only); when
            allowed in, its citation says what superseded it.
2. Answer   one model call. The reply is JSON: claims, one sentence each, every
            claim citing pack numbers; plus not_covered for what the pack lacks.
3. Check    deterministic: every claim cites something, every number exists.
            A failure BLOCKS the answer.
4. Judge    one more call: does the cited text support each claim? A "no"
            FLAGS the answer.
5. Record   the answer, the pack's chunk IDs and both llm_call ids are stored,
            so every output traces back to how it was produced.

The model only ever writes pack numbers. Code maps a number to a chunk ID, so the
model can't invent a plausible-looking chunk ID.
"""

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import Connection

from delivery_assurance.llm import LLMResult, complete
from delivery_assurance.retrieval import Hit, search


@dataclass(frozen=True)
class EvidencePack:
    """What the model is allowed to say things from, plus how it was retrieved."""
    question: str
    hits: tuple[Hit, ...]
    method: str
    k: int
    include_archived: bool

    @property
    def chunk_ids(self) -> list[str]:
        """In pack order: chunk_ids[n - 1] is what citation [n] means."""
        return [h.chunk_id for h in self.hits]

    def has(self, n: int) -> bool:
        return 1 <= n <= len(self.hits)

    def hit(self, n: int) -> Hit:
        if not self.has(n):
            raise KeyError(f"[{n}] is not in the pack (1..{len(self.hits)})")
        return self.hits[n - 1]

    def render(self) -> str:
        """The pack as the model sees it: number, citation, full text."""
        if not self.hits:
            return "(the search found nothing)"
        return "\n\n".join(f"[{n}] {h.citation}\n{h.body}"
                           for n, h in enumerate(self.hits, start=1))


def build_pack(conn: Connection, question: str, k: int = 5, method: str = "hybrid",
               include_archived: bool = False) -> EvidencePack:
    hits = search(conn, question, k=k, method=method, include_archived=include_archived)
    return EvidencePack(question, tuple(hits), method, k, include_archived)


# --- 2. Answer -----------------------------------------------------------------

ANSWER_VERSION = "grounded-answer@v1"

ANSWER_INSTRUCTIONS = """\
You answer questions for a software delivery team using ONLY the evidence pack
you are given. The pack is numbered [1], [2], ... Each item shows its source
(document, version, section) and its full text.

Rules:
- Every claim is one sentence and must be supported by the text of the pack
  items it cites. Put the item numbers in "cites"; do not write numbers or
  source names in the claim text.
- Do not use general knowledge, typical industry practice, or guesses. If the
  pack does not say it, you may not say it.
- If the question asks for something the pack does not cover, do not answer
  that part: describe it in one short line under "not_covered". If the pack
  covers nothing, return no claims.
- An item marked ARCHIVED is no longer approved. You may cite it only to say
  what used to apply and that it was superseded, never as a current rule.

Return:
- claims: the answer, as a list of {text, cites}.
- not_covered: what the question asked that the pack does not answer (may be empty).
"""


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    cites: list[int]  # pack numbers; an empty list is allowed here and BLOCKED by the check


class GroundedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claims: list[Claim]
    not_covered: list[str]


class MalformedOutput(ValueError):
    """A reply didn't validate against its schema. The call is still logged."""

    def __init__(self, result: LLMResult, error: ValidationError):
        super().__init__(f"reply failed validation (llm_call id {result.call_id}): {error}")
        self.result = result
        self.error = error


def answer_input(pack: EvidencePack) -> str:
    return f"Question:\n{pack.question}\n\nEvidence pack:\n\n{pack.render()}"


def generate_answer(pack: EvidencePack, *, prompt_version: str = ANSWER_VERSION,
                    instructions: str = ANSWER_INSTRUCTIONS,
                    **llm_options) -> tuple[GroundedAnswer, LLMResult]:
    """One model call. prompt_version/instructions are swappable so a deliberately
    ungrounded prompt can be run through the same checks (the W5-01 demo)."""
    result = complete(prompt_version, instructions, answer_input(pack),
                      output_schema=GroundedAnswer.model_json_schema(), **llm_options)
    try:
        return GroundedAnswer.model_validate_json(result.text), result
    except ValidationError as e:
        raise MalformedOutput(result, e) from e


# --- 3. Check (deterministic) --------------------------------------------------

@dataclass(frozen=True)
class CitationProblem:
    """A claim that fails the deterministic check. Any of these BLOCKS the answer."""
    claim: int     # 1-based position in answer.claims
    problem: str   # NO_CITATION or NOT_IN_PACK
    detail: str


def check_citations(answer: GroundedAnswer, pack: EvidencePack) -> list[CitationProblem]:
    """Necessary, not sufficient: a citation that exists isn't proof the cited
    text supports the claim. That's the judge's job (step 4)."""
    problems = []
    for i, claim in enumerate(answer.claims, start=1):
        if not claim.cites:
            problems.append(CitationProblem(i, "NO_CITATION", "claim cites nothing"))
        for n in claim.cites:
            if not pack.has(n):
                problems.append(CitationProblem(
                    i, "NOT_IN_PACK", f"[{n}] is not in the pack (1..{len(pack.hits)})"))
    return problems
