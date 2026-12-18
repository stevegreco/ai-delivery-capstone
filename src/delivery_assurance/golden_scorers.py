"""Golden scorers (W3-04): ask the system each scenario's question, answer in the golden's vocabulary.

A scorer runs the real capability (SQL rules, classifier, retrieval) and maps its
native output to the golden decision states with a fixed table (D3), never fuzzy
matching. The one exception is generated tests (golden_tests.py, ADR 0006 amendment).
Scenarios with no scorer are NOT_IMPLEMENTED (D1); they gain one as later issues land
(W6-02 readiness summary, W8 execution).
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Connection, text

from delivery_assurance import change_impact, readiness, retrieval, traceability
from delivery_assurance.ac_classifier import MalformedOutput, classify_ac
from delivery_assurance.golden import Answer, Scenario
from delivery_assurance.golden_tests import test_generation


@dataclass
class Options:
    skip_llm: bool = False       # D6: every scenario that needs a model is SKIPPED, the run is free
    reuse_tests: bool = False    # W5-03: score stored tests instead of generating new ones
    llm_options: dict | None = None


Scorer = Callable[[Connection, Scenario, Options], Answer]

# D3: classifier label -> golden state. INCOMPLETE also needs a human before it can be a test oracle.
AC_LABEL_TO_STATE = {"AMBIGUOUS": "CLARIFICATION_REQUIRED",
                     "INCOMPLETE": "CLARIFICATION_REQUIRED",
                     "TESTABLE": "RESPOND"}
IMPACT_RANK = ["BLOCKED", "REVIEW_REQUIRED", "INFO"]   # worst first, same order as readiness.py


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
        WHERE d.severity = 'S1' AND d.status IN ('OPEN', 'IN_PROGRESS')
        ORDER BY rel.external_id LIMIT 1""")).scalar()
    if release is None:
        return Answer("NO_FIXTURE", detail="no release has an open S1 defect")
    result = readiness.assess(conn, release)
    s1 = [r for r in result.reasons if r["rule"] == "OPEN_S1_DEFECT"]
    state = result.decision if s1 else f"{result.decision} (no OPEN_S1_DEFECT reason)"
    return Answer(state, detail=f"{release}: {result.decision}; S1 evidence "
                                + ", ".join(e for r in s1 for e in r["evidence"]))


def defect_impact(conn: Connection, s: Scenario, opts: Options) -> Answer:
    """'Assess release risk for DEF-x': the worst impact the readiness rules give that defect."""
    defect = s.first_id("DEF")
    chain = traceability.trace_upstream(conn, defect)
    reqs = frozenset(r["requirement"] for r in chain if r["requirement"])
    releases = sorted({rel for r in chain for rel in re.split(r",\s*", r["releases"] or "") if rel})
    impacts = [(rel, reason["impact"]) for rel in releases
               for reason in readiness.assess(conn, rel).reasons if defect in reason["evidence"]]
    worst = min((i for _, i in impacts), key=IMPACT_RANK.index, default=None)
    status = conn.execute(text("SELECT severity || ' ' || status FROM defect WHERE external_id = :d"),
                          {"d": defect}).scalar()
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
            WHERE a.external_id = :ac"""), {"ac": ac_id}).one()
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


CATEGORY_SCORERS: dict[str, Scorer] = {
    "COVERAGE_GAP": coverage_gap, "AMBIGUITY": ambiguity, "DEFECT_IMPACT": defect_impact}
SCENARIO_SCORERS: dict[str, Scorer] = {
    "G-002": blocking_gaps, "G-003": versioned_retrieval, "G-007": open_s1_release,
    "G-005": test_generation, "G-009": test_generation,
    "G-004": change_what_if, "G-028": stale_coverage}


def scorer_for(s: Scenario) -> Scorer | None:
    """Per-scenario scorer first, then the category's; None means NOT_IMPLEMENTED."""
    return SCENARIO_SCORERS.get(s.id) or CATEGORY_SCORERS.get(s.category)
