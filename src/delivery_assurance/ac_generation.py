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
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Connection, text

from delivery_assurance.grounding import CitationProblem, EvidencePack
from delivery_assurance.llm import LLMResult, MalformedOutput, complete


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


# --- Generation ----------------------------------------------------------------

PROMPT_VERSION = "ac-generation@v1"

INSTRUCTIONS = """\
You help a delivery team replace an acceptance criterion (AC) that is not
testable as written. You get the parent requirement, the existing AC, and an
evidence pack of numbered standards passages [1], [2], ...

Write one to three candidate ACs in Given/When/Then form. Each must let a tester
observe pass or fail without guessing. Keep the existing AC's intent; make it
observable, do not change what it is about.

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
"""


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
PLACEHOLDER = re.compile(r"<[^<>]*>")


def numbers_in(s: str) -> set[str]:
    return set(NUMBER.findall(PLACEHOLDER.sub(" ", s)))


def check_numbers(draft: ACDraft, pack: EvidencePack, target: Target) -> list[CitationProblem]:
    """BLOCKS a candidate that states a number no cited passage (or the requirement
    or the source AC) contains. Exact digit match: "800" is sourced by "<= 800 ms",
    "0.8" is not. Same shape as W5-01's citation problems, so they list together."""
    known = numbers_in(target.ac_text) | numbers_in(target.requirement_block)
    problems = []
    for i, c in enumerate(draft.candidates, start=1):
        sourced = known.union(*(numbers_in(pack.hit(n).body) for n in c.cites if pack.has(n)))
        for number in sorted(numbers_in(c.text) - sourced):
            problems.append(CitationProblem(
                i, "UNSOURCED_NUMBER", f"{number} is not in the cited text, requirement or AC"))
    return problems
