"""Release readiness rules v0 (W2-04). Encodes Doc 05 §4 as explicit, deterministic rules.

Each rule is one SQL file in sql/readiness/ that returns reason rows:
    rule, impact, requirement, priority, detail, evidence (list of row IDs)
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
