"""Score the goldens that ask for tests: G-005 and G-009 (W5-03, D8; ADR 0006 amendment).

The golden lists what the tests should cover, in prose. Generated wording never matches
it exactly, so this is the one golden scorer that uses an LLM to compare:

  1. generate   the system gets the golden's request, never its expected answer.
                Stored as EVAL, so scoring never fills the review queue.
  2. split      the expected answer into items (code, not a model)
  3. match      1 call: which test, if any, checks each item
  4. decide     code: TEST_DRAFT only if every item has a test that exists and wasn't
                BLOCKED, and every test is tied to an approved AC

Each run's matches are saved (golden_match.py), so a person can check them: an LLM's match
is a claim, not a fact.

--reuse-tests scores the latest stored tests for the same request instead of step 1.
"""

import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import Connection, text

from delivery_assurance.db import get_engine
from delivery_assurance.gen_tests_cli import GOLDEN_ACS
from delivery_assurance.golden import Answer, Scenario
from delivery_assurance.golden_match import decide, save_matches
from delivery_assurance.llm import LLMResult, MalformedOutput, complete, judge_options
from delivery_assurance.test_evidence import build_test_pack, load_test_target
from delivery_assurance.test_generation import PROMPT_VERSION, run_tests

MATCH_VERSION = "golden-test-match@v1"
MATCH_INSTRUCTIONS = """\
You check a set of test cases against a list of things they should cover. Each
test has an ID such as T12. Each item is a short phrase.

For each item, find one test that really exercises it: its setup and steps create
that situation, and its expected result checks the outcome. A test that only
mentions the topic, or that would pass without the situation occurring, does not
count. One test may cover several items.

An expected result containing a <placeholder> still counts if the test creates the
situation and it is clear which outcome is to be checked.

Return one match per item: {item, test, reason}. item is the item's number; test is
the test's ID, or null if no test covers it; reason is one short sentence.
"""


class Match(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item: int
    test: str | None
    reason: str


class Matches(BaseModel):
    model_config = ConfigDict(extra="forbid")
    matches: list[Match]


def expected_items(analysis: str) -> list[str]:
    """'Include a, b, and c.' -> ['a', 'b', 'c']"""
    body = re.sub(r"^(Include|Add)\s+", "", analysis.strip().rstrip("."))
    return [i.strip() for i in re.split(r",\s*(?:and\s+)?", body) if i.strip()]


def match_items(items: list[str], tests: list[dict], **llm_options) -> tuple[dict[int, Match], LLMResult]:
    """Item number -> its match. One naming an unknown test becomes test=None, so it reads as
    missing: the scorer never gives credit for a test that doesn't exist."""
    listed = "\n\n".join(
        f"{t['ref']} [{t['test_type']}] {t['title']}\nSetup: {t['preconditions']}\n"
        f"Steps: {' / '.join(t['steps'])}\nExpected: {t['expected_result']}" for t in tests)
    numbered = "\n".join(f"{n}. {i}" for n, i in enumerate(items, start=1))
    result = complete(MATCH_VERSION, MATCH_INSTRUCTIONS, f"Items:\n{numbered}\n\nTests:\n\n{listed}",
                      output_schema=Matches.model_json_schema(), **llm_options)
    try:
        matches = Matches.model_validate_json(result.text).matches
    except ValidationError as e:
        raise MalformedOutput(result, e) from e
    refs = {t["ref"] for t in tests}
    return {m.item: m if m.test in refs else m.model_copy(update={"test": None})
            for m in matches}, result


def stored_run(conn: Connection, ac: str, request: str) -> int | None:
    """The latest run for this AC, this request and the current prompt."""
    return conn.execute(text("""
        SELECT max(g.id) FROM grounded_output g JOIN test_candidate t ON t.grounded_output_id = g.id
        WHERE t.source_ac = :ac AND g.prompt_version = :v AND starts_with(g.question, :q)"""),
        {"ac": ac, "v": PROMPT_VERSION, "q": f"{request} | "}).scalar()


def store(golden: str, call_id: int, found: list[tuple[str, Match]], tests: list[dict],
          linked: bool) -> None:
    """In its own transaction: the runner's connection only reads."""
    with get_engine().begin() as conn:
        save_matches(conn, golden, call_id,
                     [(item, int(m.test[1:]) if m.test else None, m.reason) for item, m in found],
                     [int(t["ref"][1:]) for t in tests], linked)


def test_generation(conn: Connection, s: Scenario, opts) -> Answer:
    if opts.skip_llm:
        return Answer("SKIPPED", detail="--skip-llm")
    llm_options, cost, runs, errors = opts.llm_options or {}, Decimal(0), [], []
    for ac in GOLDEN_ACS[s.id]:
        if opts.reuse_tests:
            run_id = stored_run(conn, ac, s.request)
            if run_id is None:
                return Answer("NO_TESTS", detail=f"no stored tests for {ac}: run gen-tests --demo")
        else:
            target, domain = load_test_target(conn, ac)
            run = run_tests(target, build_test_pack(conn, target, domain, focus=s.request),
                            focus=s.request, status="EVAL",
                            judge_model=opts.judge_model, **llm_options)
            run_id, cost = run.output_id, cost + sum((c.cost_usd or 0 for c in run.calls), Decimal(0))
            errors += [f"{ac}: {run.error}"] if run.error else []
        runs.append(run_id)
    rows = [dict(r) for r in conn.execute(text("""
        SELECT 'T' || t.id AS ref, t.title, t.test_type, t.preconditions, t.steps, t.expected_result,
               t.check_status, t.cited_ids, a.status AS ac_status
        FROM test_candidate t
        LEFT JOIN acceptance_criterion a ON a.external_id = t.source_ac
        WHERE t.grounded_output_id = ANY(:runs) ORDER BY t.id"""), {"runs": runs}).mappings()]
    usable = [t for t in rows if t["check_status"] != "BLOCKED"]
    if not usable:
        return Answer("NO_TESTS", detail="; ".join([f"{len(rows)} tests, all BLOCKED", *errors])[:300],
                      cost_usd=cost)
    items = expected_items(s.expected_analysis)
    try:
        matches, call = match_items(items, usable, **judge_options(llm_options, opts.judge_model))
    except MalformedOutput as e:
        return Answer("MALFORMED", detail=str(e)[:200], cost_usd=cost + (e.result.cost_usd or 0))
    linked = all(t["ac_status"] == "APPROVED" for t in usable)
    none = Match(item=0, test=None, reason="The matcher returned nothing for this item.")
    found = [(item, matches.get(n, none)) for n, item in enumerate(items, start=1)]
    store(s.id, call.call_id, found, usable, linked)
    detail = (f"{len(usable)} usable of {len(rows)} tests "
              f"({', '.join(sorted({t['test_type'] for t in usable}))}); "
              + "; ".join(f"{item} → {m.test or 'MISSING'}" for item, m in found)
              + ("" if linked else "; NOT ALL LINKED TO AN APPROVED AC")
              + "".join(f"; {e}" for e in errors))
    docs = frozenset(m.group(0) for t in usable for i in t["cited_ids"]
                     if (m := re.match(r"DOC-\d+", i)))
    return Answer(decide([m.test for _, m in found], linked), documents=docs,
                  detail=detail, cost_usd=cost + (call.cost_usd or 0))


test_generation.__test__ = False  # a scorer, not a pytest test
