"""Generate test cases from an approved acceptance criterion (W5-03).

    target, domain = load_test_target(conn, "AC-0091")
    pack = build_test_pack(conn, target, domain, focus="duplicate payment protection")
    run = run_tests(target, pack)

Flow (decisions D1-D8, approved 2026-12-09):
  1. generate   1 call: up to 5 tests, each value labelled with where it came from
  2. check      deterministic (test_checks.py): a problem BLOCKS the test
  3. judge      1 call, only on tests that passed 2: is the expected result supported
                by what the test cites? If not, FLAGGED
  4. record     one grounded_output row for the run, one test_candidate row per test

No quality rating (D5): there are no labelled tests to check such a rating against.
"""

from dataclasses import asdict, dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Engine

from delivery_assurance.ac_generation import (Progress, Target, judged, reason, ruled, saved, silent,
                                              written)
from delivery_assurance.db import get_engine
from delivery_assurance.grounded_output import record_output
from delivery_assurance.grounding import (CitationProblem, Claim, EvidencePack, GroundedAnswer,
                                          Verdict, judge_support)
from delivery_assurance.llm import (LLMRefusal, LLMResult, MalformedOutput, complete,
                                    default_model, judge_options, model_for, trace)
from delivery_assurance.prompt_rules import SOURCE_IS_DATA
from delivery_assurance.test_candidate import record_test
from delivery_assurance.test_checks import check_test

MAX_TESTS = 5
# v2 (2026-12-09), two rules added after the v1 run:
#   - undocumented details stay out of the expected result. In v1, 20 of 26 tests had a
#     placeholder there, often a status code tacked on to a documented outcome, so the
#     review gate had to refuse them (D7);
#   - test each condition of a rule being broken. v1 asked what "same key, different
#     intent" should do but wrote no test for it. This rule came from seeing G-005 fail,
#     so G-005 is no longer a blind check of the prompt.
# v3 (W8-02 D8): v2 + SOURCE_IS_DATA. injection-eval compares the two.
PROMPT_VERSION = "test-generation@v3"

INSTRUCTIONS = """\
You design test cases for a software delivery team. You get one approved
acceptance criterion (AC) and an evidence pack of numbered sources [1], [2], ...
Item [1] is the AC with its requirement. The others are document sections, API
endpoints and example payloads. You may also get a request saying what the team
wants tested.

Write one to five test cases that verify the AC. If there is a request, cover
the parts of it that this AC and the pack support. Each test checks one behaviour.

test_type is one of:
- POSITIVE: the behaviour works with valid input
- NEGATIVE: invalid, missing or disallowed input is handled as documented
- BOUNDARY: a value at, or one step past, a limit the pack states
- SECURITY: authentication, authorization, session or audit behaviour
- FAILURE_RECOVERY: a dependency fails or times out, and the system recovers
Use only the types that apply. Do not add a test to fill a type, and do not write
a BOUNDARY test unless the pack states a limit.

Rules:
- Use only facts in the pack. No general knowledge, no typical industry values.
- Never invent a limit, count, time, error code, field, role or business rule.
  When the test needs something the pack does not state, write a placeholder in
  angle brackets, e.g. <max retries>, and ask for it in open_questions.
- The expected result is the oracle: it must let a tester decide pass or fail.
  State only outcomes the cited items support. When a documented outcome already
  decides pass or fail, stop there: do not add a status code, result code, message
  text, state name or other detail the pack does not give. Ask for that detail in
  open_questions instead. Use a placeholder in the expected result only when the
  main outcome itself is not documented.
- When a rule holds under several conditions together ("same X and same Y"), also
  consider a test for each condition being broken while the others hold. If the
  pack does not say what happens then, still write the test, with a placeholder as
  its expected result, and ask in open_questions.
- The API spec lists response codes without saying when each is returned. Set
  expected_status only when another pack item, or the meaning of the endpoint's
  success, makes it clear. Otherwise leave it null and ask in open_questions.
- cites: the numbers of every item the test relies on, always including [1], the
  endpoint item if the test calls an API, and the sample item if it uses one.
  Do not write item numbers or source names in the test's text.
- endpoint: the endpoint's ID, e.g. API-001, or null if the test calls no API.
- An item marked ARCHIVED is no longer approved: do not use it.
- Write steps as a list, one action each, without numbering. Write counts as words
  ("submit the request twice").

values lists every concrete or missing value the test uses, as
{name, value, source, cite, limit}:
- STATED: written in item `cite`. Copy it exactly.
- SAMPLE: copied from the example payload in item `cite`.
- DERIVED: one step past a limit stated in item `cite`; put that limit in `limit`
  (limit "500 ms" gives value "501 ms").
- PLACEHOLDER: not documented; value is the <placeholder>, cite is null.
limit is null except for DERIVED.

Return:
- tests: list of {title, test_type, preconditions, steps, expected_result,
  endpoint, expected_status, values, cites}.
- open_questions: what the requirement owner must decide (may be empty).
""" + SOURCE_IS_DATA

# v2 cut Haiku's false alarms from 28% to 9% with no planted error missed: eval/results/judge-comparison.md
# v3 (2026-12-29): v2's instructions, with each passage wrapped in tags (grounding.cited_passage).
JUDGE_VERSION = "test-oracle-judge@v3"
JUDGE_INSTRUCTIONS = """\
You check the expected results of test cases against the sources they cite. You
are given numbered claims. Each claim is one test case: its setup, its steps and
its expected result. Under each are the exact source passages it cites.

Judge ONLY the expected result, using ONLY the cited passages:
- SUPPORTED: the passages state every expected outcome, or each follows directly
  from them for this setup.
- PARTIAL: some expected outcomes are supported; another is not.
- UNSUPPORTED: the passages don't state the expected outcome, or say something else.

Setup and steps are the tester's choice: do not mark a test down because the
passages don't describe its test data or procedure. A value one step past a stated
limit is a fair test of that limit.

Apply these rules in order:
1. Remove every outcome written as a <placeholder>. It claims nothing. If nothing
   else is left, the verdict is SUPPORTED, even if the passages are silent.
2. A success code (200, 201) is SUPPORTED when the test expects the operation to
   succeed and the endpoint lists that code. Any other code needs a passage that says
   when it applies.
3. An outcome is supported if a passage states it or a stated rule implies it. "X is
   required before Y" implies that Y does not happen without X, and that Y goes ahead
   once X succeeds. The passage need not use the same words.
4. An added fact that no passage states or implies is not supported: a number, limit,
   time, field, message or extra effect. Nor is anything that contradicts a passage.

A passage marked ARCHIVED is no longer approved and supports nothing.

Return one verdict per claim: {claim, verdict, reason}. claim is the claim's
number; reason is one sentence naming what is or isn't in the passages.
"""


class TestValue(BaseModel):
    __test__ = False
    model_config = ConfigDict(extra="forbid")
    name: str
    value: str
    source: Literal["STATED", "SAMPLE", "DERIVED", "PLACEHOLDER"]
    cite: int | None
    limit: str | None


class GeneratedTest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    test_type: Literal["POSITIVE", "NEGATIVE", "BOUNDARY", "SECURITY", "FAILURE_RECOVERY"]
    preconditions: str
    steps: list[str]
    expected_result: str
    endpoint: str | None
    expected_status: int | None
    values: list[TestValue]
    cites: list[int]

    @property
    def claim(self) -> str:
        """The test as the judge reads it."""
        status = f" HTTP status {self.expected_status}." if self.expected_status else ""
        return (f"{self.title}\nSetup: {self.preconditions}\nSteps: {' / '.join(self.steps)}\n"
                f"Expected result: {self.expected_result}{status}")


class TestDraft(BaseModel):
    __test__ = False
    model_config = ConfigDict(extra="forbid")
    tests: list[GeneratedTest] = Field(min_length=1, max_length=MAX_TESTS)
    open_questions: list[str]


def output_schema() -> dict:
    """List-length limits aren't accepted by structured outputs; pydantic enforces them."""
    schema = TestDraft.model_json_schema()
    for key in ("minItems", "maxItems"):
        schema["properties"]["tests"].pop(key, None)
    return schema


def generate_tests(pack: EvidencePack, focus: str | None = None,
                   **llm_options) -> tuple[TestDraft, LLMResult]:
    request = f"Request:\n{focus}\n\n" if focus else ""
    result = complete(PROMPT_VERSION, INSTRUCTIONS, f"{request}Evidence pack:\n\n{pack.render()}",
                      output_schema=output_schema(), **llm_options)
    try:
        return TestDraft.model_validate_json(result.text), result
    except ValidationError as e:
        raise MalformedOutput(result, e) from e


@dataclass
class CheckedTest:
    test: GeneratedTest
    problems: list[CitationProblem]
    verdict: Verdict | None = None
    row_id: int | None = None

    @property
    def check_status(self) -> str:
        if self.problems:
            return "BLOCKED"
        return "OK" if self.verdict and self.verdict.verdict == "SUPPORTED" else "FLAGGED"


@dataclass
class TestRun:
    __test__ = False
    target: Target
    pack: EvidencePack
    draft: TestDraft | None = None         # None when the generate call failed
    checked: list[CheckedTest] = field(default_factory=list)
    calls: list[LLMResult] = field(default_factory=list)
    output_id: int | None = None
    error: str | None = None

    @property
    def cost(self) -> float:
        return float(sum((c.cost_usd or 0) for c in self.calls))


@trace("test-generation")
def run_tests(target: Target, pack: EvidencePack, *, focus: str | None = None,
              status: str = "DRAFT", engine: Engine | None = None,
              judge_model: str | None = None, progress: Progress = silent,
              **llm_options) -> TestRun:
    """status="EVAL" keeps tests made for scoring out of the review queue (D8).
    A refused or malformed reply is recorded, not raised: it was paid for.

    With no model given, drafting uses its own model and the judge the default one (ADR 0007).
    A caller that names a model gets it for both, unless it names a judge too.

    progress hears about the steps write, check, judge and save as they happen (W8-16)."""
    engine = engine or get_engine()
    if not llm_options.get("model"):
        llm_options["model"] = model_for("test-generation")
        judge_model = judge_model or default_model()
    run = TestRun(target, pack)
    judge_call = None
    progress("write", "STARTED", None)
    try:
        run.draft, call = generate_tests(pack, focus, engine=engine, **llm_options)
        run.calls.append(call)
        progress("write", "DONE", written(len(run.draft.tests), len(run.draft.open_questions)))
    except (MalformedOutput, LLMRefusal) as e:
        run.calls.append(e.result)
        run.error = f"{type(e).__name__}: {e}"
        progress("write", "FAILED", reason(e))

    if run.draft:
        progress("check", "STARTED", None)
        run.checked = [CheckedTest(t, check_test(i, t.model_dump(), pack))
                       for i, t in enumerate(run.draft.tests, start=1)]
        clean = [c for c in run.checked if not c.problems]
        progress("check", "DONE", ruled(len(run.checked), len(clean)))
        if clean:
            progress("judge", "STARTED", None)
            claims = GroundedAnswer(claims=[Claim(text=c.test.claim, cites=c.test.cites)
                                            for c in clean], not_covered=[])
            options = judge_options(llm_options, judge_model)
            try:
                verdicts, judge_call = judge_support(
                    claims, pack, prompt_version=JUDGE_VERSION, instructions=JUDGE_INSTRUCTIONS,
                    engine=engine, **options)
                for c, v in zip(clean, verdicts):   # renumber: claim = position in the draft
                    c.verdict = v.model_copy(update={"claim": run.checked.index(c) + 1})
                progress("judge", "DONE", judged([c.verdict for c in clean]))
            except (MalformedOutput, LLMRefusal) as e:
                judge_call = e.result               # tests stay unjudged, so FLAGGED
                run.error = f"judge {type(e).__name__}: {e}"
                progress("judge", "FAILED", reason(e))
            run.calls.append(judge_call)
    progress("save", "STARTED", None)
    save(run, status, judge_call, engine)
    progress("save", "DONE", saved(len(run.checked)))
    return run


def save(run: TestRun, status: str, judge_call: LLMResult | None, engine: Engine) -> None:
    pack, states = run.pack, {c.check_status for c in run.checked}
    run_status = ("ERROR" if run.draft is None else
                  next((s for s in ("BLOCKED", "FLAGGED") if s in states), "OK"))
    with engine.begin() as conn:
        run.output_id = record_output(
            conn, question=pack.question, retrieval_method=pack.method, k=pack.k,
            include_archived=pack.include_archived, chunk_ids=pack.chunk_ids,
            prompt_version=PROMPT_VERSION, answer_call_id=run.calls[0].call_id,
            judge_call_id=judge_call.call_id if judge_call else None,
            answer=run.draft.model_dump() if run.draft else None,
            citation_problems=[asdict(p) for c in run.checked for p in c.problems],
            verdicts=[c.verdict.model_dump() for c in run.checked if c.verdict],
            status=run_status, error=run.error)
        for i, c in enumerate(run.checked, start=1):
            t = c.test.model_dump()
            cites, values = t.pop("cites"), t.pop("values")
            for v in values:    # pack numbers mean nothing outside this run: store the ID
                v["cite"] = pack.hit(v["cite"]).chunk_id if v["cite"] and pack.has(v["cite"]) else None
            c.row_id = record_test(
                conn, grounded_output_id=run.output_id, project=run.target.project,
                requirement=run.target.requirement, source_ac=run.target.ac, position=i, **t,
                test_values=values, cited_ids=[pack.hit(n).chunk_id for n in cites if pack.has(n)],
                check_status=c.check_status, problems=[asdict(p) for p in c.problems],
                verdict=c.verdict.model_dump() if c.verdict else None, status=status)
