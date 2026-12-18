"""Release readiness rules v0 (W2-04). Encodes Doc 05 §4 as explicit, deterministic rules.

Each rule is one SQL file in sql/readiness/ that returns reason rows:
    rule, impact, requirement, priority, item, detail, evidence (list of row IDs)
`item` is what the reason is about (a defect, requirement or test): the key a risk acceptance
names (W6-02).
Python only collects the reasons and takes the worst impact (decision R6).
No LLM here: the decision must be reproducible and auditable (an LLM may explain it later, W6-02).
"""

from dataclasses import dataclass, field

from sqlalchemy import Connection, text

from delivery_assurance.traceability import run_sql

# Worst first. INFO reasons are listed but never change the decision (R1).
IMPACT_ORDER = ("BLOCKED", "REVIEW_REQUIRED", "INFO")

# One entry per SQL file in sql/readiness/, in the order reasons are reported.
RULE_FILES = ["open_defects", "uncovered", "latest_runs"]

# Requirements with no active test that block the release (W6-02 D3 split the old
# UNCOVERED_BLOCKING rule in two, so that only the P0 case can be accepted).
BLOCKING_GAP_RULES = ("UNCOVERED_P0", "UNCOVERED_RELEASE_BLOCKING")


@dataclass
class Readiness:
    release: str
    decision: str                      # BLOCKED, REVIEW_REQUIRED or READY
    reasons: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def decide(reasons: list[dict]) -> str:
    """The worst impact among the reasons; READY when nothing blocks or needs review."""
    impacts = {r["impact"] for r in reasons}
    for impact in IMPACT_ORDER[:2]:
        if impact in impacts:
            return impact
    return "READY"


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
    reasons.sort(key=lambda r: IMPACT_ORDER.index(r["impact"]))  # stable: keeps rule order
    return Readiness(release, decide(reasons), reasons,
                     notes=["No waiver or risk-acceptance data exists, so no reason is waived (v0)."])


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
    out += ["## Notes", ""] + [f"- {n}" for n in result.notes]
    return "\n".join(out) + "\n"


def main() -> None:
    import argparse

    from delivery_assurance.db import get_engine

    parser = argparse.ArgumentParser(description="Release readiness decision with reasons.")
    parser.add_argument("release", help="e.g. R26.10")
    args = parser.parse_args()
    with get_engine().connect() as conn:
        print(render(assess(conn, args.release)), end="")


if __name__ == "__main__":
    main()
