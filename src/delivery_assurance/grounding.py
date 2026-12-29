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

from dataclasses import asdict, dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import Connection, Engine

from delivery_assurance.db import get_engine
from delivery_assurance.grounded_output import record_output

from delivery_assurance.llm import (LLMRefusal, LLMResult, MalformedOutput, complete,
                                    judge_options, trace)
from delivery_assurance.prompt_rules import SOURCE_IS_DATA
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

# v2 (W8-02 D8): v1 + SOURCE_IS_DATA. injection-eval compares the two.
# v3 (W8-19): v2 + LEAD_RULE, so the first claim is the answer. eval-answers compares the two.
ANSWER_VERSION = "grounded-answer@v3"

LEAD_RULE = """\
- The first claim answers the question directly, in plain words a busy reader
  can act on. Don't open with background, a definition or a caveat.
- Plain words must not say more than the cited text. Don't add a reason, a
  purpose, a consequence or a word like "always" that it doesn't state, and keep
  its conditions ("where applicable", "normally").
- After it, add at most three claims, only ones the reader needs to understand or
  act on that answer, most important first.
- A claim is about the subject, never about the pack. What the pack doesn't say
  goes under "not_covered" and nowhere else. If the pack doesn't answer the
  question, return no claims.
"""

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
""" + LEAD_RULE + """
Return:
- claims: the answer, as a list of {text, cites}.
- not_covered: what the question asked that the pack does not answer (may be empty).
""" + SOURCE_IS_DATA


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    cites: list[int]  # pack numbers; an empty list is allowed here and BLOCKED by the check


class GroundedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claims: list[Claim]
    not_covered: list[str]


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


# --- 4. Judge (support check) --------------------------------------------------

# v2 (2026-12-08): passages now carry their full citation, ARCHIVED label included,
# and one rule says what a claim built on archived text may and may not do.
# v1 saw only chunk ID + text, so old guidance stated as a current rule passed.
# v3 (2026-12-29): same instructions, but each passage is wrapped in tags (cited_passage).
JUDGE_VERSION = "grounding-judge@v3"
# The same rules + QUESTION_RULE, for claims that answer a question. Drafted ACs answer none, so they
# keep the prompt above: with the rule but no question, Haiku accepted a false "Yes, ..." 20 times in 20.
ANSWER_JUDGE_VERSION = "answer-judge@v1"

JUDGE_RULES = """\
You check whether claims are supported by the source text they cite. You are
given numbered claims; under each are the exact source passages it cites.

For each claim decide, using ONLY the cited passages (not general knowledge,
not other claims' passages):
- SUPPORTED: the passages state the claim, or it follows directly from them.
- PARTIAL: part of the claim is stated; another part (a number, a condition,
  an extra step) is not.
- UNSUPPORTED: the passages don't state it, or say something different.

A claim that adds a specific value, actor or rule not present in its passages
is at most PARTIAL, however plausible it sounds.

A passage marked ARCHIVED is no longer approved. A claim that states archived
guidance as what applies now is UNSUPPORTED, even if the passage says it word
for word. It is SUPPORTED only if it says the guidance is old or superseded.
"""

QUESTION_RULE = """
If a question is shown first, the claims answer it. Use it only to understand what
a claim means:
- It is never evidence. A fact, number or condition found in the question but not
  in the passages is not supported.
- Judge an opening "Yes" or "No" as the answer it gives to the question. It is
  supported if the passages lead to that answer, even if they never use the word.
  If they lead to the opposite answer, the claim is UNSUPPORTED.
"""

JUDGE_RETURN = """
Return one verdict per claim: {claim, verdict, reason}. claim is the claim's
number; reason is one sentence naming what is or isn't in the passages.
"""

JUDGE_INSTRUCTIONS = JUDGE_RULES + JUDGE_RETURN
ANSWER_JUDGE_INSTRUCTIONS = JUDGE_RULES + QUESTION_RULE + JUDGE_RETURN

Support = Literal["SUPPORTED", "PARTIAL", "UNSUPPORTED"]


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim: int
    verdict: Support
    reason: str


class Judgement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdicts: list[Verdict]


def cited_passage(n: int, source: str, body: str) -> str:
    """One passage as a judge reads it. The closing tag shows where it ends: without it, Haiku
    rejected true claims that quoted a passage's text after a blank line."""
    return f'<passage n="{n}" source="{source}">\n{body}\n</passage>'


def judge_input(answer: GroundedAnswer, pack: EvidencePack, question: str | None = None) -> str:
    """Each claim with only the passages it cites. The judge never sees the rest of
    the pack, so 'supported somewhere in the pack' can't pass for 'supported by
    what was cited'. question: only for claims that answer one. Drafted ACs and tests don't."""
    parts = [f"Question the claims answer:\n<question>\n{question}\n</question>"] if question else []
    for i, claim in enumerate(answer.claims, start=1):
        passages = "\n".join(cited_passage(n, pack.hit(n).citation, pack.hit(n).body)
                             for n in claim.cites)
        parts.append(f"Claim {i}: {claim.text}\nCited passages:\n{passages}")
    return "\n\n".join(parts)


def judge_support(answer: GroundedAnswer, pack: EvidencePack, *, question: str | None = None,
                  prompt_version: str = JUDGE_VERSION, instructions: str = JUDGE_INSTRUCTIONS,
                  **llm_options) -> tuple[list[Verdict], LLMResult]:
    """prompt_version/instructions are swappable: W5-03 judges a test's expected
    result, not a plain claim. Run only on answers that passed check_citations (every cite resolves).
    Returns one verdict per claim, in claim order. A claim the judge skipped
    gets UNSUPPORTED: a missing verdict must not read as a pass."""
    if QUESTION_RULE in instructions and not (question and question.strip()):
        raise ValueError("this judge prompt needs the question: without one, it accepts false claims")
    result = complete(prompt_version, instructions, judge_input(answer, pack, question),
                      output_schema=Judgement.model_json_schema(), **llm_options)
    try:
        given = {v.claim: v for v in Judgement.model_validate_json(result.text).verdicts}
    except ValidationError as e:
        raise MalformedOutput(result, e) from e
    return [given.get(i) or Verdict(claim=i, verdict="UNSUPPORTED",
                                    reason="the judge returned no verdict for this claim")
            for i in range(1, len(answer.claims) + 1)], result


def judge_answer(answer: GroundedAnswer, pack: EvidencePack, **llm_options) -> tuple[list[Verdict], LLMResult]:
    """judge_support for an answer: the judge also sees the question, as context, never as evidence."""
    return judge_support(answer, pack, question=pack.question, prompt_version=ANSWER_JUDGE_VERSION,
                         instructions=ANSWER_JUDGE_INSTRUCTIONS, **llm_options)


# --- 5. Whole flow + record ----------------------------------------------------

@dataclass(frozen=True)
class Grounded:
    pack: EvidencePack
    answer: GroundedAnswer | None  # None only when the answer call itself failed
    problems: list[CitationProblem]
    verdicts: list[Verdict]
    status: str          # OK, FLAGGED, BLOCKED or ERROR
    output_id: int       # grounded_output row
    answer_call: LLMResult
    judge_call: LLMResult | None
    error: str | None    # set only when status is ERROR


def status_of(problems: list[CitationProblem], verdicts: list[Verdict]) -> str:
    if problems:
        return "BLOCKED"
    if any(v.verdict != "SUPPORTED" for v in verdicts):
        return "FLAGGED"
    return "OK"


@trace("grounded-answer")
def ground(pack: EvidencePack, *, prompt_version: str = ANSWER_VERSION,
           instructions: str = ANSWER_INSTRUCTIONS, engine: Engine | None = None,
           judge_model: str | None = None, **llm_options) -> Grounded:
    """Answer from the pack, check it, judge it if the check passed, record it.

    A BLOCKED answer isn't judged: its citations don't resolve, so there's
    nothing to judge against, and the extra call would be wasted money. An
    answer with no claims (everything not_covered) has nothing to judge either.

    A reply that fails validation, or a refusal, from either call is recorded as
    ERROR rather than raised: the call was logged and paid for, so its run must
    be traceable too. (A network error before any reply has no llm_call row and
    nothing to trace; that still raises.)

    judge_model: run the judge on a different model from the answer (e.g. Sonnet
    judging Opus), so the two calls don't share one model's blind spots. None
    means the same model as the answer. The judge's model is in its llm_call row.
    """
    judge_kw = judge_options(llm_options, judge_model)
    answer, answer_call, judge_call, error = None, None, None, None
    problems: list[CitationProblem] = []
    verdicts: list[Verdict] = []
    try:
        answer, answer_call = generate_answer(pack, prompt_version=prompt_version,
                                              instructions=instructions, engine=engine,
                                              **llm_options)
        problems = check_citations(answer, pack)
        if not problems and answer.claims:
            verdicts, judge_call = judge_answer(answer, pack, engine=engine, **judge_kw)
    except (MalformedOutput, LLMRefusal) as e:
        error = f"{type(e).__name__}: {e}"
        if answer_call is None:
            answer_call = e.result
        else:
            judge_call = e.result
    status = "ERROR" if error else status_of(problems, verdicts)
    with (engine or get_engine()).begin() as conn:
        output_id = record_output(
            conn, question=pack.question, retrieval_method=pack.method, k=pack.k,
            include_archived=pack.include_archived, chunk_ids=pack.chunk_ids,
            prompt_version=prompt_version, answer_call_id=answer_call.call_id,
            judge_call_id=judge_call.call_id if judge_call else None,
            answer=answer.model_dump() if answer else None,
            citation_problems=[asdict(p) for p in problems],
            verdicts=[v.model_dump() for v in verdicts], status=status, error=error)
    return Grounded(pack, answer, problems, verdicts, status, output_id, answer_call,
                    judge_call, error)
