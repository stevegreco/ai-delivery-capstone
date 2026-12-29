"""Release readiness rules v0 (W2-04). Encodes Doc 05 §4 as explicit, deterministic rules.

Each rule is one SQL file in sql/readiness/ that returns reason rows:
    rule, impact, requirement, priority, item, detail, evidence (list of row IDs)
`item` is what the reason is about (a defect, requirement, test, or the release itself): the key a risk acceptance
names (W6-02).
Python only collects the reasons, applies documented risk acceptances (W6-02) and takes the
worst impact (decision R6).

W6-02 ladder (D3), worst first:
    BLOCKED          any BLOCKED reason
    REVIEW_REQUIRED  any REVIEW_REQUIRED reason
    READY_WITH_RISK  nothing blocks or needs review, but at least one risk was accepted
    READY            none of the above (INFO reasons never count)
An accepted reason keeps its rule and evidence; its impact becomes ACCEPTED_RISK and the
acceptance (who, why, when, RA-n) is added to it, so it is shown as a reason, not dropped.
No LLM is called here: the decision must be reproducible and auditable (an LLM may explain it
later, W6-02). UNCLEAR_CRITERIA reads labels a model saved earlier (W8-02 D5), so it is always INFO
and can't change the decision (D6).
"""

from dataclasses import dataclass, field

from sqlalchemy import Connection, text

from delivery_assurance import ac_labels, risk_acceptance
from delivery_assurance.traceability import run_sql

# Worst first. INFO reasons are listed but never change the decision (R1).
IMPACT_ORDER = ("BLOCKED", "REVIEW_REQUIRED", "ACCEPTED_RISK", "INFO")
# The decision each impact leads to, worst first (D3).
DECISION_FOR = {"BLOCKED": "BLOCKED", "REVIEW_REQUIRED": "REVIEW_REQUIRED",
                "ACCEPTED_RISK": "READY_WITH_RISK"}
DECISIONS = ("BLOCKED", "REVIEW_REQUIRED", "READY_WITH_RISK", "READY")

# One entry per SQL file in sql/readiness/, in the order reasons are reported.
RULE_FILES = ["no_scope", "open_defects", "uncovered", "latest_runs"]

# Rules built in Python from other queries, after the SQL files (W6-02 D4).
STALE_RULE = "STALE_TEST"

# Projects where every approved criterion needs an active test (W8-27, ADR 0015 D3).
CRITERIA_RULE = ("DEMO",)

# Requirements with no active test that block the release (W6-02 D3 split the old
# UNCOVERED_BLOCKING rule in two, so that only the P0 case can be accepted).
BLOCKING_GAP_RULES = ("UNCOVERED_P0", "UNCOVERED_RELEASE_BLOCKING")


@dataclass
class Readiness:
    release: str
    decision: str                      # one of DECISIONS
    reasons: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    ambiguity: str = ""                # one line: how many criteria were rated, how many are unclear
    unrated: int = 0                   # criteria in scope with no clarity label yet


def decide(reasons: list[dict]) -> str:
    """The decision for the worst impact among the reasons; READY when only INFO is left."""
    impacts = {r["impact"] for r in reasons}
    return next((DECISION_FOR[i] for i in IMPACT_ORDER if i in impacts and i in DECISION_FOR),
                "READY")


def stale_reasons(conn: Connection, release: str, project: str = "REFERENCE") -> list[dict]:
    """STALE_TEST (W6-02 D4): a checked test whose last PASS predates its requirement's current
    version or an agreed change (W6-01's stale_tests query), or can't be dated against either
    (W7-03 D6), so a person must decide whether the old PASS still holds -> REVIEW_REQUIRED.
    One reason per (requirement, test); every signal present goes in the detail and its IDs in
    the evidence. A test that also has no run in this release is reported by
    LATEST_RUN_NOT_RUN as well: two different facts."""
    from delivery_assurance.change_impact import stale_tests   # change_impact imports retrieval

    checked = {(r["requirement"], r["test"]): r["priority"]
               for r in run_sql(conn, "readiness/checked_tests", release=release, project=project)}
    merged: dict[tuple[str, str], dict] = {}
    for s in stale_tests(conn, release, project):
        key = (s["requirement"], s["test"])
        if key not in checked:
            continue
        reason = merged.setdefault(key, {
            "rule": STALE_RULE, "impact": "REVIEW_REQUIRED", "requirement": s["requirement"],
            "priority": checked[key], "item": s["test"], "signals": [], "detail": "", "evidence": []})
        reason["signals"].append(s["rule"])
        reason["detail"] += ("; " if reason["detail"] else f"{s['test']} is stale: ") + s["detail"]
        reason["evidence"] += [e for e in s["evidence"] if e not in reason["evidence"]]
    return sorted(merged.values(), key=lambda r: (r["priority"], r["requirement"], r["item"]))


def apply_acceptances(reasons: list[dict], accepted: dict[tuple[str, str], dict]) -> list[str]:
    """Mark each reason a documented acceptance covers as ACCEPTED_RISK, in place.
    Returns notes on acceptances that matched no reason (the defect was closed, the gap
    covered, or the severity changed): recorded, but not in force for this decision."""
    used = set()
    for r in reasons:
        key = (r["rule"], r["item"])
        if key in accepted and r["rule"] in risk_acceptance.ACCEPTABLE_RULES:
            a = accepted[key]
            ra = risk_acceptance.evidence_id(a["id"])
            r["impact"] = "ACCEPTED_RISK"
            r["acceptance"] = {"id": ra, "accepted_by": a["accepted_by"], "reason": a["reason"],
                               "recorded_at": a["recorded_at"]}
            r["detail"] += (f" | Risk accepted by {a['accepted_by']} on "
                            f"{a['recorded_at']:%Y-%m-%d} ({ra}): {a['reason']}")
            r["evidence"] = [*r["evidence"], ra]
            used.add(key)
    return [f"{risk_acceptance.evidence_id(a['id'])} ({rule} {item}) matches no current reason, "
            "so it doesn't apply." for (rule, item), a in accepted.items() if (rule, item) not in used]


def assess(conn: Connection, release: str, project: str = "REFERENCE") -> Readiness:
    exists = conn.execute(text(
        "SELECT 1 FROM release rel JOIN project p ON p.id = rel.project_id "
        "WHERE p.key = :project AND rel.external_id = :release"),
        {"project": project, "release": release}).first()
    if not exists:
        raise ValueError(f"unknown release {release} in project {project}")

    reasons = []
    for name in RULE_FILES:
        reasons += run_sql(conn, f"readiness/{name}", release=release, project=project)
    if project in CRITERIA_RULE:
        reasons += run_sql(conn, "readiness/untested_criteria", release=release, project=project)
    reasons += stale_reasons(conn, release, project)
    unclear, ambiguity, unrated = ac_labels.unclear_criteria(conn, release, project)
    reasons += unclear
    accepted = risk_acceptance.current(conn, release, project)
    notes = apply_acceptances(reasons, accepted)
    reasons.sort(key=lambda r: IMPACT_ORDER.index(r["impact"]))  # stable: keeps rule order
    n = len(accepted) - len(notes)
    notes.insert(0, f"{n} documented risk acceptance{'' if n == 1 else 's'} applied."
                 if n else "No documented risk acceptance applies to this release.")
    return Readiness(release, decide(reasons), reasons, notes=notes, ambiguity=ambiguity,
                     unrated=unrated)


def render(result: Readiness) -> str:
    """The decision and its reasons as Markdown, worst impact first."""
    from collections import Counter
    from itertools import groupby

    from delivery_assurance.report import table

    out = [f"# Readiness: {result.release}", "", f"**Decision: {result.decision}**", ""]
    counts = Counter((r["impact"], r["rule"]) for r in result.reasons)
    out += ["| impact | rule | count |", "|---|---|---|"]
    out += [f"| {impact} | {rule} | {n} |" for (impact, rule), n in counts.items()]
    out.append("")
    for impact, group in groupby(result.reasons, key=lambda r: r["impact"]):
        rows = [{**r, "evidence": ", ".join(r["evidence"]) or "-"} for r in group]
        out += [f"## {impact}", "",
                table(rows, ["rule", "requirement", "priority", "detail", "evidence"]), ""]
    out += ["## Notes", ""] + [f"- {n}" for n in [*result.notes, result.ambiguity] if n]
    return "\n".join(out) + "\n"


def main() -> None:
    import argparse

    from delivery_assurance.db import get_engine

    parser = argparse.ArgumentParser(description="Release readiness decision with reasons.")
    parser.add_argument("release", help="e.g. R26.10")
    parser.add_argument("--project", default="REFERENCE", help="project key, e.g. SET_A (W7-02)")
    args = parser.parse_args()
    with get_engine().connect() as conn:
        print(render(assess(conn, args.release, args.project)), end="")


if __name__ == "__main__":
    main()
