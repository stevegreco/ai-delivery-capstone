"""Documented risk acceptances (W6-02): table risk_acceptance and `uv run accept-risk`.

Doc 05 §4: an open S2 defect "normally" blocks a release "unless a documented risk
acceptance exists"; T1: a P0 with no active test "blocks release unless formally waived".
The dataset has no acceptances, so this is where a person records one.

    uv run accept-risk R26.11 OPEN_S2_DEFECT DEF-0040 --reason "Workaround documented in runbook"
    uv run accept-risk R26.11 UNCOVERED_P0 REQ-090 --reason "..." --by "Jane Doe"
    uv run accept-risk R26.11 OPEN_S2_DEFECT DEF-0040 --revoke --reason "Workaround failed"
    uv run accept-risk --list R26.11

Decisions (W6-02):
  D2 its own table on UsageBase, so rebuild-db never drops it. Append-only: a revocation is a
     new row, and an acceptance's current state is its latest row. The person is a typed name
     (default `git config user.name`), a claim, as in the review gate.
  D3 only OPEN_S2_DEFECT and UNCOVERED_P0 can be accepted. An acceptance names a release, a
     rule and an item (the defect or the requirement), and applies only while the readiness
     rules still give that exact reason: an accepted S2 that becomes S1 is a different rule,
     so the acceptance stops applying by itself.

No LLM here. The readiness rules read the acceptances (readiness.assess).
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, Connection, DateTime, Text, func, inspect, insert, text
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.llm.usage import UsageBase

ACCEPTABLE_RULES = ("OPEN_S2_DEFECT", "UNCOVERED_P0")
ACTIONS = ("ACCEPT", "REVOKE")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class RiskAcceptance(UsageBase):
    __tablename__ = "risk_acceptance"
    __table_args__ = (
        CheckConstraint(_in("rule", ACCEPTABLE_RULES), name="rule"),
        CheckConstraint(_in("action", ACTIONS), name="action"),
        # Documented means a reason and a name, every time, revocations included.
        CheckConstraint("btrim(reason) <> ''", name="has_reason"),
        CheckConstraint("btrim(accepted_by) <> ''", name="has_person"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now())
    project: Mapped[str] = mapped_column(Text)
    release: Mapped[str] = mapped_column(Text)        # external IDs, so a data reload keeps them
    rule: Mapped[str] = mapped_column(Text)
    item: Mapped[str] = mapped_column(Text)           # the reason's item: a defect or a requirement
    action: Mapped[str] = mapped_column(Text)
    accepted_by: Mapped[str] = mapped_column(Text)    # who accepted or revoked it
    reason: Mapped[str] = mapped_column(Text)


def evidence_id(acceptance_id: int) -> str:
    """How an acceptance is cited next to row IDs."""
    return f"RA-{acceptance_id}"


def can_accept(reason: dict) -> bool:
    """Whether a person may accept this readiness reason. `record` checks it again."""
    return reason["rule"] in ACCEPTABLE_RULES and reason["impact"] == "BLOCKED"


def current(conn: Connection, release: str, project: str = "REFERENCE") -> dict[tuple[str, str], dict]:
    """(rule, item) -> the acceptance in force for this release. Read-only: no table yet
    means no acceptances, so reading readiness never creates anything."""
    if not inspect(conn).has_table("risk_acceptance"):
        return {}
    rows = conn.execute(text("""
        SELECT DISTINCT ON (rule, item) id, rule, item, action, accepted_by, reason, recorded_at
        FROM risk_acceptance
        WHERE project = :project AND release = :release
        ORDER BY rule, item, recorded_at DESC, id DESC"""),
        {"project": project, "release": release}).mappings()
    return {(r["rule"], r["item"]): dict(r) for r in rows if r["action"] == "ACCEPT"}


class AcceptanceError(ValueError):
    pass


def record(conn: Connection, release: str, rule: str, item: str, *, accepted_by: str,
           reason: str, action: str = "ACCEPT", project: str = "REFERENCE") -> int:
    """Accept (or revoke) one reason. Refused unless it would change something: an accept
    needs the readiness rules to give that reason now, unaccepted; a revoke needs it accepted."""
    from delivery_assurance.readiness import assess   # readiness imports this module

    if action not in ACTIONS:
        raise AcceptanceError(f"action must be one of {', '.join(ACTIONS)}")
    if rule not in ACCEPTABLE_RULES:
        raise AcceptanceError(f"{rule} can't be accepted; only {', '.join(ACCEPTABLE_RULES)} can "
                              "(Doc 05 §4 and T1)")
    if not reason.strip() or not accepted_by.strip():
        raise AcceptanceError("a risk acceptance needs a reason and a name")
    UsageBase.metadata.create_all(conn, tables=[RiskAcceptance.__table__], checkfirst=True)
    in_force = (rule, item) in current(conn, release, project)
    if action == "REVOKE" and not in_force:
        raise AcceptanceError(f"no acceptance in force for {rule} {item} in {release}")
    if action == "ACCEPT":
        if in_force:
            raise AcceptanceError(f"{rule} {item} is already accepted in {release}")
        try:
            reasons = assess(conn, release, project).reasons
        except ValueError as e:                        # an unknown release
            raise AcceptanceError(str(e)) from e
        given = {(r["rule"], r["item"]) for r in reasons}
        if (rule, item) not in given:
            raise AcceptanceError(f"the readiness rules give no {rule} reason for {item} in "
                                  f"{release}, so there is nothing to accept")
    return conn.execute(insert(RiskAcceptance).values(
        project=project, release=release, rule=rule, item=item, action=action,
        accepted_by=accepted_by.strip(), reason=reason.strip()).returning(RiskAcceptance.id)).scalar_one()


def history(conn: Connection, release: str, project: str = "REFERENCE") -> list[dict]:
    if not inspect(conn).has_table("risk_acceptance"):
        return []
    return [dict(r) for r in conn.execute(text("""
        SELECT id, recorded_at, rule, item, action, accepted_by, reason FROM risk_acceptance
        WHERE project = :project AND release = :release ORDER BY recorded_at, id"""),
        {"project": project, "release": release}).mappings()]


def main() -> None:
    import argparse
    import sys

    from delivery_assurance.db import get_engine
    from delivery_assurance.review import default_reviewer

    ap = argparse.ArgumentParser(description="Record or revoke a documented risk acceptance.")
    ap.add_argument("release", help="e.g. R26.11")
    ap.add_argument("rule", nargs="?", choices=ACCEPTABLE_RULES)
    ap.add_argument("item", nargs="?", help="the defect (OPEN_S2_DEFECT) or requirement (UNCOVERED_P0)")
    ap.add_argument("--reason", help="why the risk is acceptable (or, with --revoke, why not any more)")
    ap.add_argument("--by", help="who accepts it (default: git config user.name)")
    ap.add_argument("--revoke", action="store_true")
    ap.add_argument("--list", action="store_true", help="every acceptance and revocation for the release")
    args = ap.parse_args()

    with get_engine().begin() as conn:
        if args.list:
            for r in history(conn, args.release):
                print(f"{evidence_id(r['id'])}  {r['recorded_at']:%Y-%m-%d %H:%M}  {r['action']:<6}  "
                      f"{r['rule']} {r['item']}  by {r['accepted_by']}: {r['reason']}")
            return
        if not (args.rule and args.item and args.reason):
            ap.error("rule, item and --reason are required")
        try:
            new = record(conn, args.release, args.rule, args.item, reason=args.reason,
                         accepted_by=args.by or default_reviewer(),
                         action="REVOKE" if args.revoke else "ACCEPT")
        except AcceptanceError as e:
            sys.exit(str(e))
    print(f"{evidence_id(new)} recorded. `uv run readiness {args.release}` shows the effect.")


if __name__ == "__main__":
    main()
