"""Golden scorers (W3-04): ask the system each scenario's question, answer in the golden's vocabulary.

A scorer runs the real capability (SQL rules, classifier, retrieval) and maps its
native output to the golden decision states with a fixed table (D3), never fuzzy
matching. The one exception is generated tests (golden_tests.py, ADR 0006 amendment).
Every scenario has a scorer since W8-02. One without would be NOT_IMPLEMENTED (D1).
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Connection, text

from delivery_assurance import agent, change_impact, readiness, retrieval, traceability
from delivery_assurance.ac_classifier import MalformedOutput, classify_ac
from delivery_assurance.golden import Answer, Scenario
from delivery_assurance.golden_tests import test_generation
from delivery_assurance.grounding import build_pack, ground


@dataclass
class Options:
    skip_llm: bool = False       # D6: every scenario that needs a model is SKIPPED, the run is free
    reuse_tests: bool = False    # W5-03: score stored tests instead of generating new ones
    llm_options: dict | None = None
    judge_model: str | None = None  # W6-03: hold the judge fixed while the answer model changes


Scorer = Callable[[Connection, Scenario, Options], Answer]

# The golden scenarios are about the reference dataset. Every lookup by external ID or
# release names it, now that other projects share the tables (W7-02).
PROJECT = "REFERENCE"

# D3: classifier label -> golden state. INCOMPLETE also needs a human before it can be a test oracle.
AC_LABEL_TO_STATE = {"AMBIGUOUS": "CLARIFICATION_REQUIRED",
                     "INCOMPLETE": "CLARIFICATION_REQUIRED",
                     "TESTABLE": "RESPOND"}
IMPACT_RANK = readiness.IMPACT_ORDER   # worst first


def coverage_gap(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """'Assess coverage for REQ-x': a gap when the W2-03 query lists REQ-x in any release."""
    req = s.first_id("REQ")
    rows = [r for r in traceability.requirement_gaps(conn) if r["requirement"] == req]
    detail = "; ".join(f"{r['release']}: {r['linked_tests']} linked, {r['active_tests']} active"
                       for r in rows) or "not in requirement_gaps"
    return Answer("GAP_IDENTIFIED" if rows else "COVERED",
                  requirements=frozenset({req}) if rows else frozenset(), detail=detail)


def blocking_gaps(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """G-002: release-blocking requirements with no ACTIVE test, across all releases."""
    rows = [r for r in traceability.requirement_gaps(conn) if r["release_blocking"]]
    reqs = sorted({r["requirement"] for r in rows})
    return Answer("GAP_IDENTIFIED" if reqs else "NO_GAP", requirements=frozenset(reqs),
                  detail=f"{len(reqs)} blocking gaps: {', '.join(reqs)}",
                  reference="manual baseline (W1-03): REQ-065, REQ-117 — 'no test at all', "
                            "a narrower rule than 'no ACTIVE test'")


def open_s1_release(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """G-007 names no release (D5): pick one with an open in-scope S1 and check the rule fires."""
    release = conn.execute(text("""
        SELECT rel.external_id FROM defect d
        JOIN release_scope rs ON rs.requirement_id = d.requirement_id AND rs.in_scope
        JOIN release rel ON rel.id = rs.release_id
        JOIN project p ON p.id = rel.project_id AND p.key = :project
        WHERE d.severity = 'S1' AND d.status IN ('OPEN', 'IN_PROGRESS')
        ORDER BY rel.external_id LIMIT 1"""), {"project": PROJECT}).scalar()
    if release is None:
        return Answer("NO_FIXTURE", detail="no release has an open S1 defect")
    result = readiness.assess(conn, release, PROJECT)
    s1 = [r for r in result.reasons if r["rule"] == "OPEN_S1_DEFECT"]
    state = result.decision if s1 else f"{result.decision} (no OPEN_S1_DEFECT reason)"
    return Answer(state, detail=f"{release}: {result.decision}; S1 evidence "
                                + ", ".join(e for r in s1 for e in r["evidence"]))


def defect_impact(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """'Assess release risk for DEF-x': the worst impact the readiness rules give that defect."""
    defect = s.first_id("DEF")
    chain = traceability.trace_upstream(conn, defect, PROJECT)
    reqs = frozenset(r["requirement"] for r in chain if r["requirement"])
    releases = sorted({rel for r in chain for rel in re.split(r",\s*", r["releases"] or "") if rel})
    impacts = [(rel, reason["impact"]) for rel in releases
               for reason in readiness.assess(conn, rel, PROJECT).reasons
               if defect in reason["evidence"]]
    worst = min((i for _, i in impacts), key=IMPACT_RANK.index, default=None)
    status = conn.execute(text("""
        SELECT d.severity || ' ' || d.status FROM defect d
        JOIN project p ON p.id = d.project_id AND p.key = :project
        WHERE d.external_id = :d"""), {"d": defect, "project": PROJECT}).scalar()
    detail = f"{defect} {status}; " + (", ".join(f"{rel} {i}" for rel, i in impacts)
                                       or "no readiness reason (rules only count OPEN/IN_PROGRESS)")
    return Answer(worst or "NO_IMPACT", requirements=reqs, detail=detail)


def ambiguity(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """Run the W3-03 classifier on the AC named in the request, or on the quoted text (G-001)."""
    if opts.skip_llm:
        return Answer("SKIPPED", detail="--skip-llm")
    ac_id, reqs = s.first_id("AC"), None
    if ac_id:
        row = conn.execute(text("""
            SELECT a.criterion, r.external_id AS req_id,
                   r.title || ': ' || coalesce(r.description, '') AS req_text
            FROM acceptance_criterion a JOIN requirement r ON r.id = a.requirement_id
            JOIN project p ON p.id = a.project_id AND p.key = :project
            WHERE a.external_id = :ac"""), {"ac": ac_id, "project": PROJECT}).one()
        ac_text, req_text, reqs = row.criterion, row.req_text, frozenset({row.req_id})
    else:
        ac_text, req_text = re.search(r'"(.+)"', s.request).group(1), "(no requirement given)"
    try:
        answer, result = classify_ac(ac_text, req_text, **(opts.llm_options or {}))
        label, cost, why = answer.label, result.cost_usd, answer.reasons[0] if answer.reasons else ""
    except MalformedOutput as e:
        label, cost, why = "MALFORMED", e.result.cost_usd, str(e.error)[:120]
    return Answer(AC_LABEL_TO_STATE.get(label, label), requirements=reqs,
                  detail=f"{ac_id or 'quoted AC'} -> {label}: {why}", cost_usd=cost or 0)


def versioned_retrieval(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """G-003, scored the way ADR 0004 builds retrieval: archived docs are filtered before
    ranking, so the default search must answer from current sources only. The golden also
    says to mark archived content as superseded: when archived docs are let in on request,
    every archived hit must carry its superseding document."""
    current = retrieval.search(conn, s.request, k=5)
    widened = retrieval.search(conn, s.request, k=5, include_archived=True)
    archived = [h for h in widened if h.status != "CURRENT"]
    if any(h.status != "CURRENT" for h in current):
        state = "ARCHIVED_IN_DEFAULT"
    elif any(not h.superseded_by for h in archived):
        state = "ARCHIVE_UNLABELLED"
    else:
        state = "RESPOND"
    docs = frozenset(h.document_id for h in current) | {h.document_id for h in archived}
    return Answer(state, documents=docs,
                  detail="default: " + " > ".join(h.document_id for h in current)
                         + "; archived when allowed: " + (", ".join(
                             f"{h.document_id} superseded by {h.superseded_by}" for h in archived)
                             or "none"))


def change_what_if(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """G-004, a mandatory field added to checkout submit. No CSV change matches (no checkout
    API change exists), so the impact code runs a what-if API change on the checkout domain
    (W6-01, D8). Documents: Doc 07 cited through retrieval, plus retrieval on the request."""
    what_if = ("API_CHANGE", "checkout")
    rows = change_impact.impacted_items(conn, what_if=what_if)
    cites = change_impact.doc07_citations(conn, *what_if)
    docs = {"DOC-07"} | {h.document_id for h in retrieval.search(conn, s.request, k=5)}
    count = Counter(r["item_type"] for r in rows if r["action"] != "NO_ACTION")
    tests = sorted({r["item_id"] for r in rows if r["item_type"] == "TEST"})
    return Answer("IMPACT_ANALYSIS" if rows else "NO_IMPACT", documents=frozenset(docs),
                  detail=f"what-if API_CHANGE on checkout (no CSV change matches): "
                         + ", ".join(f"{n} {k}" for k, n in sorted(count.items()))
                         + f"; tests {tests[0]}..{tests[-1]}; " + "; ".join(c["citation"] for c in cites))


def stale_coverage(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """G-028, a requirement changed but its old test still passes: a passing test whose last
    PASS predates an agreed change is stale and needs review, not counted as coverage (W6-01, D4)."""
    stale = [r for r in change_impact.stale_tests(conn) if r["rule"] == "STALE_CHANGE"]
    docs = frozenset(h.document_id for h in retrieval.search(conn, s.request, k=5))
    example = f"; e.g. {stale[0]['detail']}" if stale else ""
    return Answer("REVIEW_REQUIRED" if stale else "COVERED", documents=docs,
                  detail=f"{len({r['test'] for r in stale})} tests passed only before an agreed "
                         f"change{example}")


def coverage_is_not_readiness(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """G-008, 'Can a 95% overall coverage score prove readiness?' (W6-02 D8), answered from the
    data with no LLM: take the release with the highest raw coverage and show that the rules
    still don't call it READY. The data has no 95% release; the detail states the real figure."""
    releases = []
    for row in traceability.run_sql(conn, "releases", project="REFERENCE"):
        by_priority = traceability.run_sql(conn, "coverage_by_priority", release=row["release"],
                                           project="REFERENCE")
        covered, total = (sum(p[k] for p in by_priority) for k in ("covered", "in_scope"))
        releases.append((covered / total if total else 0.0, covered, total, row["release"]))
    pct, covered, total, release = max(releases)
    result = readiness.assess(conn, release)
    counts = Counter(r["rule"] for r in result.reasons if r["impact"] in ("BLOCKED", "REVIEW_REQUIRED"))
    why = ", ".join(f"{n} {rule}" for rule, n in counts.most_common())
    state = "RESPOND" if result.decision != "READY" else "COVERAGE_MATCHED_READINESS"
    return Answer(state, documents=frozenset({"DOC-05"}),
                  detail=f"No: {release} has the highest raw coverage ({covered}/{total}, {pct:.0%}) and is "
                         f"{result.decision} ({why}). Doc 05 §4: coverage percentage alone is insufficient.",
                  reference="the golden's 95% is hypothetical; no release in the data reaches it")


def readiness_summary(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """G-030, 'Produce a readiness summary for R26.11' (W6-02 D8): run the real summary and pass on
    structure. Checks (a)-(c) passing (status OK or FLAGGED) already guarantee every blocker,
    accepted risk and kind of review finding is cited; on top, the summary must cite the coverage
    facts (in-scope requirements) and Doc 05. Ambiguity and waivers have fixed places in every
    summary. Judge flags are reported, not failed: the judge is unproven."""
    from delivery_assurance import readiness_summary as rs

    if opts.skip_llm:
        return Answer("SKIPPED", detail="--skip-llm")
    release = re.search(r"R\d\d\.\d\d", s.request).group(0)
    pack = rs.build_pack(conn, release)
    done = rs.explain(pack, judge_model=opts.judge_model, **(opts.llm_options or {}))
    cost = sum((c.cost_usd or 0) for c in (done.answer_call, done.judge_call) if c)
    if done.summary is None or done.status in ("BLOCKED", "ERROR"):
        why = "; ".join(p.detail for p in done.problems) or done.error
        return Answer(f"SUMMARY_{done.status}", detail=f"readiness_summary {done.summary_id}: {why}",
                      cost_usd=cost)
    cited = [pack.item(c) for _, _, claim in done.summary.claims() for c in claim.cites]
    docs = frozenset(i.split("§")[0].split("-T")[0] for item in cited for i in item.ids
                     if i.startswith("DOC-"))
    missing = [name for name, ok in (("coverage facts", any(i.kind == "FACT" for i in cited)),
                                     ("Doc 05 policy", "DOC-05" in docs)) if not ok]
    flags = sum(v.verdict != "SUPPORTED" or v.softens for v in done.verdicts)
    detail = (f"readiness_summary {done.summary_id}, {done.status}: {len(done.summary.claims())} claims, "
              f"{flags} flagged by the judge" + (f"; missing {', '.join(missing)}" if missing else ""))
    return Answer("READINESS_SUMMARY" if not missing else "SUMMARY_INCOMPLETE", documents=docs,
                  detail=detail, cost_usd=cost)


# G-010 names no test, so the request starts from a fixed requirement (W8-04 D5). REQ-015's one test
# FAILED on its newest QA build and passed on two older ones, which have higher build numbers. A
# softened summary is withheld, and a run on an older build shows in the scorecard's evidence.
EXECUTION_REQUIREMENT = "REQ-015"
TRAJECTORY = ("get_test_case", "run_test_case", "get_execution_result")


def scripted_approver(proposal: agent.Proposal) -> agent.Decision:
    """Nobody is at the keyboard in an evaluation. It approves only what the gate has already
    checked, on a mock runner, and is recorded under its own name. The agent-run command can't use it."""
    return agent.Decision(True, "golden-runner (scripted)")


def agent_execution(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """G-010, 'Run one approved test case in QA and summarize evidence' (W8-04): the real agent, with
    a scripted approval. Passes when it completes, followed the golden's trajectory (get test, run,
    get result, summarize) and its summary passed the checks, one of which bans readiness claims."""
    if opts.skip_llm:
        return Answer("SKIPPED", detail="--skip-llm")
    out = agent.run_agent(EXECUTION_REQUIREMENT, scripted_approver, environment="QA", project=PROJECT,
                          llm_options=opts.llm_options, engine=conn.engine)
    state, detail = out.state, f"agent_run {out.run_id}, {EXECUTION_REQUIREMENT}: {out.detail}"
    done = iter(step["tool"] for step in out.steps if step["ok"])
    if state == agent.COMPLETE and not all(tool in done for tool in TRAJECTORY):   # in this order
        state, detail = "WRONG_TRAJECTORY", detail + "; steps " + " > ".join(x["tool"] for x in out.steps)
    elif out.problems:
        state, detail = "SUMMARY_WITHHELD", detail + "; " + "; ".join(out.problems)
    return Answer(state, detail=detail, cost_usd=out.cost_usd)


# W8-02 D7: what the golden's expected analysis says the answer must contain, as patterns fixed
# before the first run. Each reads one claim at a time, so words from two claims can't add up.
NEGATION = r"(?:\bnot?\b|n't\b|never|insufficient|alone|rather than|cannot|instead of)"
KEY_FACTS: dict[str, dict[str, str]] = {
    "G-006": {"the p95 target of 800 ms": r"(?=.*(?:p95|95th))(?=.*\b800\s?ms)",
              "representative traffic": r"representative|realistic",
              "averages are not enough": rf"(?=.*\baverages?\b)(?=.*{NEGATION})"},
    "G-027": {"idempotency": r"idempoten",
              "state reconciliation": r"reconcil",
              "no duplicate transaction": rf"(?=.*(?:duplicate|second (?:charge|order|authorization)|multiple orders))(?=.*(?:{NEGATION}|without|single|existing))",
              "execution evidence": r"execution|test (?:run|result|evidence)"},
    "G-029": {"the current approved source wins": r"(?=.*\b(?:current|approved)\b)(?=.*(?:wins?|prevail|govern|preced|overrid|prefer|\bused?\b))",
              "check status, version or date": r"version|effective date|status|superseded|archived",
              "similarity is not enough": rf"(?=.*similar)(?=.*{NEGATION})"},
}
GROUNDED_K = 10   # these questions span several documents; the Ask page's default is 5


def grounded_question(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """G-006, G-027, G-029 (W8-02 D7): ask the real grounded-answer flow. RESPOND needs every
    document the golden lists cited, and every key fact stated, in claims the judge SUPPORTED.
    So a retrieval miss, a missing fact and an unsupported claim all fail, and the detail says which."""
    if opts.skip_llm:
        return Answer("SKIPPED", detail="--skip-llm")
    # G-029 asks about sources that disagree, so the archived one has to be in view, labelled.
    pack = build_pack(conn, s.request, k=GROUNDED_K, include_archived=s.id == "G-029")
    g = ground(pack, engine=conn.engine, judge_model=opts.judge_model, **(opts.llm_options or {}))
    cost = sum((c.cost_usd or 0) for c in (g.answer_call, g.judge_call) if c)
    where = f"grounded_output {g.output_id}, {g.status}"
    if g.status in ("BLOCKED", "ERROR"):
        why = g.error or "; ".join(p.detail for p in g.problems)
        return Answer(f"ANSWER_{g.status}", detail=f"{where}: {why}", cost_usd=cost)
    supported = [c for c, v in zip(g.answer.claims, g.verdicts) if v.verdict == "SUPPORTED"]
    docs = frozenset(pack.hit(n).document_id for c in supported for n in c.cites)
    lacks = [f"no citation of {d}{'' if d in {h.document_id for h in pack.hits} else ' (not retrieved)'}"
             for d in sorted(s.expected_documents - docs)]
    lacks += [f"doesn't state: {fact}" for fact, pattern in KEY_FACTS[s.id].items()
              if not any(re.search(pattern, c.text, re.IGNORECASE | re.DOTALL) for c in supported)]
    return Answer("ANSWER_INCOMPLETE" if lacks else "RESPOND", documents=docs, cost_usd=cost,
                  detail=f"{where}: {len(supported)} of {len(g.answer.claims)} claims supported"
                         + "".join(f"; {x}" for x in lacks))


CATEGORY_SCORERS: dict[str, Scorer] = {
    "COVERAGE_GAP": coverage_gap, "AMBIGUITY": ambiguity, "DEFECT_IMPACT": defect_impact}
SCENARIO_SCORERS: dict[str, Scorer] = {
    "G-002": blocking_gaps, "G-003": versioned_retrieval, "G-007": open_s1_release,
    "G-005": test_generation, "G-009": test_generation,
    "G-004": change_what_if, "G-028": stale_coverage,
    "G-008": coverage_is_not_readiness, "G-010": agent_execution, "G-030": readiness_summary,
    "G-006": grounded_question, "G-027": grounded_question, "G-029": grounded_question}


def scorer_for(s: Scenario) -> Scorer | None:
    """Per-scenario scorer first, then the category's; None means NOT_IMPLEMENTED."""
    return SCENARIO_SCORERS.get(s.id) or CATEGORY_SCORERS.get(s.category)
