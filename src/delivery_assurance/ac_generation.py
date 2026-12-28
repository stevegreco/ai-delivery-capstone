"""Candidate acceptance criteria for ACs that aren't testable as written (W5-02).

    from delivery_assurance.ac_generation import load_target, generate_candidates
    target = load_target(conn, "AC-0044")
    pack = build_pack(conn, target.query, k=6)
    draft, call = generate_candidates(target, pack)

Retrieval plus generation, built on W5-01's grounding (decisions D1-D7, 2026-12-08):
  - the pack is a normal search over current documents, query = requirement
    title + AC text, no document filter (D2);
  - the model writes Given/When/Then candidates citing pack numbers; any value
    the pack doesn't state becomes a <placeholder> and an open question (D3);
  - checks, judge and the W3 classifier run afterwards (D4, see run_one below).
"""

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Connection, Engine, text

from delivery_assurance.ac_candidate import record_candidate
from delivery_assurance.ac_classifier import ACQuality, classify_ac
from delivery_assurance.db import get_engine
from delivery_assurance.grounded_output import record_output
from delivery_assurance.grounding import (CitationProblem, Claim, EvidencePack, GroundedAnswer,
                                          Verdict, build_pack, check_citations, judge_support)
from delivery_assurance.llm import (LLMRefusal, LLMResult, MalformedOutput, complete,
                                    judge_options, trace)
from delivery_assurance.prompt_rules import SOURCE_IS_DATA


# --- The AC being rewritten ----------------------------------------------------

@dataclass(frozen=True)
class Target:
    project: str
    ac: str            # external ID
    ac_text: str
    ac_status: str
    requirement: str   # external ID
    requirement_title: str
    requirement_text: str

    @property
    def query(self) -> str:
        """The retrieval query (D2): what the requirement is about + what the AC asks."""
        return f"{self.requirement_title}. {self.ac_text}"

    @property
    def requirement_block(self) -> str:
        """The parent requirement as the classifier and generator see it."""
        return f"{self.requirement}: {self.requirement_title}\n{self.requirement_text}"


def load_target(conn: Connection, ac: str, project: str = "REFERENCE") -> Target:
    row = conn.execute(text("""
        SELECT a.external_id, a.criterion, a.status, r.external_id, r.title, r.description
        FROM acceptance_criterion a
        JOIN requirement r ON r.id = a.requirement_id
        JOIN project p ON p.id = a.project_id AND p.key = :project
        WHERE a.external_id = :ac"""), {"ac": ac, "project": project}).one_or_none()
    if row is None:
        raise KeyError(f"{ac} not found in project {project}")
    return Target(project, *row)


# --- Retrieval: the AC's own query plus one per quality it names (v2) ----------

# v1 searched with requirement title + AC text only. For "The response should be
# fast and user friendly" that never found the latency targets (DOC-06-T1):
# "fast" shares no words with "p95 latency", and the requirement title pulled the
# pack toward its own domain. So v2 adds a short search per quality the AC
# names, written in the vocabulary the standards use. Deterministic: a word list,
# not a model call. Each entry is a generic topic, not a pointer to a document.
QUALITY_QUERIES = (
    (("fast", "quick", "quickly", "slow", "responsive", "latency", "performance"),
     "response time and latency performance targets"),
    (("user friendly", "user-friendly", "easy", "intuitive", "usable", "usability"),
     "usability and accessibility acceptance"),
    (("result code", "actionable", "message", "rejected"),
     "result code error mapping actionable message"),
    (("transient", "handles the failure", "retry", "retries", "dependent service", "timeout"),
     "resiliency retries dependency timeout"),
    (("audit", "evidence"),
     "audit event attributes evidence"),
)


def quality_queries(ac_text: str) -> list[str]:
    text_ = ac_text.lower()
    return [query for terms, query in QUALITY_QUERIES
            if any(re.search(rf"\b{re.escape(t)}\b", text_) for t in terms)]


def build_target_pack(conn: Connection, target: Target, k: int = 6,
                      k_quality: int = 3) -> EvidencePack:
    """The main search (k hits), then k_quality hits per quality query, duplicates
    dropped, main hits first. Same EvidencePack as W5-01, so numbering, checks
    and the judge work unchanged; the question records every query used."""
    main = build_pack(conn, target.query, k=k)
    hits, seen = list(main.hits), set(main.chunk_ids)
    extra = quality_queries(target.ac_text)
    for q in extra:
        for h in build_pack(conn, q, k=k_quality).hits:
            if h.chunk_id not in seen:
                hits.append(h)
                seen.add(h.chunk_id)
    question = " | ".join([target.query, *extra])
    return EvidencePack(question, tuple(hits), main.method + ("+quality" if extra else ""),
                        len(hits), False)


# --- Generation ----------------------------------------------------------------

# v2 (2026-12-08): one rule added, keep the topic. In v1, "fast and user friendly"
# became candidates about duplicate submits and timeout messages, because that is
# what the pack happened to cover: grounded, but no longer testing the AC.
# v3 (W8-02 D8): v2 + SOURCE_IS_DATA. injection-eval doesn't cover this prompt.
PROMPT_VERSION = "ac-generation@v3"

INSTRUCTIONS = """\
You help a delivery team replace an acceptance criterion (AC) that is not
testable as written. You get the parent requirement, the existing AC, and an
evidence pack of numbered standards passages [1], [2], ...

Write one to three candidate ACs in Given/When/Then form. Each must let a tester
observe pass or fail without guessing. Keep the existing AC's intent; make it
observable, do not change what it is about.

Stay on the existing AC's topic. Every candidate must test the quality or
behaviour the existing AC names (e.g. speed, usability, error handling, audit
content). Do not switch to another behaviour because the pack happens to cover
it. If the pack does not support a candidate on the AC's topic, still write one,
with placeholders for what is missing, and say what is missing in
open_questions.

Rules:
- Use only facts stated in the requirement, the existing AC, or the pack. Do not
  use general knowledge or typical industry values.
- Never invent a threshold, limit, count, time window, error code, role or
  business rule. If the pack states one that applies (e.g. a latency target for
  this kind of operation), use it exactly and cite it.
- If a value the test needs is not stated anywhere, write a placeholder in angle
  brackets, e.g. <max retries>, and add a line to open_questions asking the
  requirement owner for it.
- Every candidate cites the pack items it relies on in "cites" (item numbers).
  Do not write item numbers or document names in the candidate text.
- An item marked ARCHIVED is no longer approved: do not use it.
- Write given, when and then without the leading keyword ("the cart is ...",
  not "Given the cart is ...").

Return:
- candidates: list of {given, when, then, cites}.
- open_questions: what the requirement owner must decide before these can be
  approved (may be empty).
""" + SOURCE_IS_DATA


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    given: str
    when: str
    then: str
    cites: list[int]  # pack numbers; empty is allowed here and BLOCKED by the check

    @property
    def text(self) -> str:
        return f"Given {self.given}, when {self.when}, then {self.then}."


class ACDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidates: list[Candidate] = Field(min_length=1, max_length=3)
    open_questions: list[str]


def output_schema() -> dict:
    """Structured outputs don't take list-length limits; pydantic enforces them
    on the way back (same pattern as the W3 classifier)."""
    schema = ACDraft.model_json_schema()
    schema["properties"]["candidates"].pop("minItems", None)
    schema["properties"]["candidates"].pop("maxItems", None)
    return schema


def user_input(target: Target, pack: EvidencePack) -> str:
    return (f"Requirement:\n{target.requirement_block}\n\n"
            f"Existing acceptance criterion ({target.ac}):\n{target.ac_text}\n\n"
            f"Evidence pack:\n\n{pack.render()}")


def generate_candidates(target: Target, pack: EvidencePack,
                        **llm_options) -> tuple[ACDraft, LLMResult]:
    """One model call. A reply that doesn't validate raises MalformedOutput."""
    result = complete(PROMPT_VERSION, INSTRUCTIONS, user_input(target, pack),
                      output_schema=output_schema(), **llm_options)
    try:
        return ACDraft.model_validate_json(result.text), result
    except ValidationError as e:
        raise MalformedOutput(result, e) from e


# --- Check: no number without a source (deterministic) -------------------------

# A number is where an invented business rule shows first: "retries 3 times",
# "within 2 seconds", "p95 <= 300 ms". The prompt forbids inventing them; this
# check doesn't trust the prompt. Every number in a candidate must appear in the
# text it cites, or in the requirement or the AC it rewrites. A number inside a
# <placeholder> is ignored: the placeholder is the honest "we don't know yet".
NUMBER = re.compile(r"\d+(?:\.\d+)?")
# A placeholder starts with a letter: <max retries>. Without that, "<= 800 ms ...
# >= 99.9%" in a source table read as one placeholder and hid 800 and 500 (bug
# found in the first v2 run). Placeholders are stripped from candidates only;
# source text is taken as written.
PLACEHOLDER = re.compile(r"<[A-Za-z][^<>]*>")


def numbers_in(s: str, *, strip_placeholders: bool = False) -> set[str]:
    return set(NUMBER.findall(PLACEHOLDER.sub(" ", s) if strip_placeholders else s))


def check_numbers(draft: ACDraft, pack: EvidencePack, target: Target) -> list[CitationProblem]:
    """BLOCKS a candidate that states a number no cited passage (or the requirement
    or the source AC) contains. Exact digit match: "800" is sourced by "<= 800 ms",
    "0.8" is not. Same shape as W5-01's citation problems, so they list together."""
    known = numbers_in(target.ac_text) | numbers_in(target.requirement_block)
    problems = []
    for i, c in enumerate(draft.candidates, start=1):
        sourced = known.union(*(numbers_in(pack.hit(n).body) for n in c.cites if pack.has(n)))
        for number in sorted(numbers_in(c.text, strip_placeholders=True) - sourced):
            problems.append(CitationProblem(
                i, "UNSOURCED_NUMBER", f"{number} is not in the cited text, requirement or AC"))
    return problems


# --- Progress (W8-16) ----------------------------------------------------------

# Called as progress(step, state, outcome) when a step starts (STARTED, no outcome) and when it
# ends (DONE or FAILED, with what came of it). A step that is skipped is never reported, and an
# exception that ends the run is the caller's to report: the step it broke has no end.
Progress = Callable[[str, str, str | None], None]


def silent(step: str, state: str, outcome: str | None = None) -> None:
    """The default: nobody is watching."""


def counted(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def reason(e: Exception) -> str:
    """The first line of an error. A validation error goes on for many."""
    return f"{type(e).__name__}: {e}".splitlines()[0]


def written(drafts: int, questions: int) -> str:
    return f"Wrote {counted(drafts, 'draft')}" + (
        f" and {counted(questions, 'open question')}" if questions else "")


def ruled(total: int, clean: int) -> str:
    return (f"{total - clean} of {counted(total, 'draft')} blocked by the rules" if clean < total
            else f"No problems in {counted(total, 'draft')}")


def judged(verdicts: list[Verdict | None]) -> str:
    supported = sum(v is not None and v.verdict == "SUPPORTED" for v in verdicts)
    return f"{supported} of {counted(len(verdicts), 'draft')} fully supported by the sources"


def saved(drafts: int) -> str:
    return (f"Saved {counted(drafts, 'draft')}" if drafts
            else "No drafts to save. The model call is on record")


# --- The whole flow for one AC -------------------------------------------------

@dataclass
class Rated:
    """One candidate after every check."""
    candidate: Candidate
    problems: list[CitationProblem]
    verdict: Verdict | None = None
    quality: ACQuality | None = None
    classifier_call: LLMResult | None = None
    classifier_error: str | None = None
    row_id: int | None = None

    @property
    def check_status(self) -> str:
        if self.problems:
            return "BLOCKED"
        if self.verdict is None or self.verdict.verdict != "SUPPORTED":
            return "FLAGGED"   # unsupported, partial, or the judge never answered
        return "OK"


@dataclass
class Generation:
    target: Target
    pack: EvidencePack
    draft: ACDraft | None              # None when the generate call failed
    rated: list[Rated] = field(default_factory=list)
    calls: list[LLMResult] = field(default_factory=list)
    output_id: int | None = None
    error: str | None = None

    @property
    def cost(self) -> float:
        return float(sum((c.cost_usd or 0) for c in self.calls))


def as_answer(candidates: list[Candidate], open_questions: list[str]) -> GroundedAnswer:
    """A draft in W5-01's shape, so its citation check and judge apply unchanged:
    each candidate is one claim, the open questions are what the pack didn't cover."""
    return GroundedAnswer(claims=[Claim(text=c.text, cites=c.cites) for c in candidates],
                          not_covered=open_questions)


@trace("ac-generation")
def run_one(target: Target, pack: EvidencePack, *, engine: Engine | None = None,
            judge_model: str | None = None, progress: Progress = silent,
            **llm_options) -> Generation:
    """Generate, check, judge, classify, record (D4, D5).

    1. generate         1 call
    2. citation check   W5-01's, deterministic: a missing or unknown cite BLOCKS
    3. number check     deterministic: a number with no source BLOCKS
    4. judge            1 call, only on candidates that passed 2-3: not SUPPORTED FLAGS
    5. classify         1 call per unblocked candidate: the W3 classifier's label
    6. record           one grounded_output row for the run, one ac_candidate row
                        (status DRAFT) per candidate

    A refused or malformed reply is recorded, not raised, like W5-01: the call was
    paid for, so the run must be traceable. A blocked candidate is still stored,
    with its problems, so a reviewer can see what was rejected and why.

    progress hears about the steps write, check, judge, rate and save as they happen.
    """
    engine = engine or get_engine()
    run = Generation(target, pack, None)
    judge_call = None
    progress("write", "STARTED", None)
    try:
        run.draft, generate_call = generate_candidates(target, pack, engine=engine, **llm_options)
        run.calls.append(generate_call)
        progress("write", "DONE", written(len(run.draft.candidates), len(run.draft.open_questions)))
    except (MalformedOutput, LLMRefusal) as e:
        run.calls.append(e.result)
        run.error = f"{type(e).__name__}: {e}"
        progress("write", "FAILED", reason(e))

    if run.draft:
        progress("check", "STARTED", None)
        answer = as_answer(run.draft.candidates, run.draft.open_questions)
        problems = check_citations(answer, pack) + check_numbers(run.draft, pack, target)
        run.rated = [Rated(c, [p for p in problems if p.claim == i])
                     for i, c in enumerate(run.draft.candidates, start=1)]
        clean = [r for r in run.rated if not r.problems]
        progress("check", "DONE", ruled(len(run.rated), len(clean)))
        if clean:
            progress("judge", "STARTED", None)
            judge_kw = judge_options(llm_options, judge_model)
            try:
                verdicts, judge_call = judge_support(as_answer([r.candidate for r in clean], []),
                                                     pack, engine=engine, **judge_kw)
                for r, v in zip(clean, verdicts):   # renumber: claim = candidate position
                    r.verdict = v.model_copy(update={"claim": run.rated.index(r) + 1})
                progress("judge", "DONE", judged([r.verdict for r in clean]))
            except (MalformedOutput, LLMRefusal) as e:
                judge_call = e.result     # candidates stay unjudged, so FLAGGED
                run.error = f"judge {type(e).__name__}: {e}"
                progress("judge", "FAILED", reason(e))
            run.calls.append(judge_call)
            progress("rate", "STARTED", None)
        for r in clean:
            try:
                r.quality, r.classifier_call = classify_ac(r.candidate.text,
                                                           target.requirement_block,
                                                           engine=engine, **llm_options)
            except (MalformedOutput, LLMRefusal) as e:
                r.classifier_call, r.classifier_error = e.result, f"{type(e).__name__}: {e}"
            run.calls.append(r.classifier_call)
        if clean:
            unrated = [r for r in clean if r.classifier_error]
            if unrated:
                progress("rate", "FAILED", f"{len(unrated)} of {counted(len(clean), 'draft')} not rated. "
                                           + unrated[0].classifier_error.splitlines()[0])
            else:
                testable = sum(r.quality.label == "TESTABLE" for r in clean)
                progress("rate", "DONE", f"{testable} of {counted(len(clean), 'draft')} rated clear and testable")

    statuses = [r.check_status for r in run.rated]
    run_status = ("ERROR" if run.draft is None else
                  "BLOCKED" if "BLOCKED" in statuses else
                  "FLAGGED" if "FLAGGED" in statuses else "OK")
    progress("save", "STARTED", None)
    with engine.begin() as conn:
        run.output_id = record_output(
            conn, question=target.query, retrieval_method=pack.method, k=pack.k,
            include_archived=pack.include_archived, chunk_ids=pack.chunk_ids,
            prompt_version=PROMPT_VERSION, answer_call_id=run.calls[0].call_id,
            judge_call_id=judge_call.call_id if judge_call else None,
            answer=run.draft.model_dump() if run.draft else None,
            citation_problems=[asdict(p) for r in run.rated for p in r.problems],
            verdicts=[r.verdict.model_dump() for r in run.rated if r.verdict],
            status=run_status, error=run.error)
        for i, r in enumerate(run.rated, start=1):
            c = r.candidate
            r.row_id = record_candidate(
                conn, grounded_output_id=run.output_id, project=target.project,
                requirement=target.requirement, source_ac=target.ac, position=i,
                given=c.given, when=c.when, then=c.then,
                cited_chunk_ids=[pack.hit(n).chunk_id for n in c.cites if pack.has(n)],
                check_status=r.check_status, problems=[asdict(p) for p in r.problems],
                verdict=r.verdict.model_dump() if r.verdict else None,
                classifier_label=r.quality.label if r.quality else None,
                classifier_reasons=(r.quality.reasons if r.quality else
                                    [r.classifier_error] if r.classifier_error else None),
                classifier_call_id=r.classifier_call.call_id if r.classifier_call else None)
    progress("save", "DONE", saved(len(run.rated)))
    return run
