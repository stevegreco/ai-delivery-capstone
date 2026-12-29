"""One command to rebuild the database from every project's sources: `uv run rebuild-db`.

Each project in ADAPTERS is loaded in turn (W7-02, ADR 0011 decision 2): its adapter fills
the canonical staging tables, then the same checks and promotion run on them. All of it is
ONE transaction: if anything fails, the database is left exactly as it was. Running it twice
gives the same result.

Every project uses the schema `staging` while it loads, then it is parked as
staging_<key> so the next project can use it. The reference project's staging goes back to
`staging` at the end, where it always was.
"""

from dataclasses import dataclass

from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from delivery_assurance import defect_log, test_log
from delivery_assurance.adapters import ADAPTERS
from delivery_assurance.adapters.contract import Staged
from delivery_assurance.checks import run_checks
from delivery_assurance.db import get_engine
from delivery_assurance.promote import print_counts, promote
from delivery_assurance.review_graph import materialize, materialize_tests, missing_approvals
from delivery_assurance.staging import parked_schema, reset, start_run

EXAMPLES = 5  # issue rows shown per check in the report


@dataclass
class Loaded:
    key: str
    project_id: int
    run_id: int
    staged: Staged


def rebuild(conn: Connection) -> list[Loaded]:
    reset(conn)
    loaded = []
    for adapter in ADAPTERS:
        project_id, run_id = start_run(conn, adapter.key, adapter.name, adapter.kind)
        staged = adapter.stage(Session(bind=conn), run_id)
        run_checks(conn, run_id)
        promote(conn, run_id, project_id)
        # Approved AI rows are derived from review_decision, which survives the
        # reload; put them back (W5-04, D2). Both calls skip rows already there, so
        # running them after each project adds each project's own approvals.
        materialize(conn)
        materialize_tests(conn)   # after the ACs they verify (W5-03)
        test_log.materialize(conn)   # after the tests it names (W8-27)
        defect_log.materialize(conn)   # W8-30
        conn.execute(text(f'ALTER SCHEMA staging RENAME TO "{parked_schema(adapter.key)}"'))
        loaded.append(Loaded(adapter.key, project_id, run_id, staged))
    conn.execute(text(f'ALTER SCHEMA "{parked_schema(ADAPTERS[0].key)}" RENAME TO staging'))
    # clock_timestamp(), not now(): now() is frozen at the start of the transaction.
    conn.execute(text("UPDATE ingestion_run SET finished_at = clock_timestamp()"))
    return loaded


def staging_schema(index: int, key: str) -> str:
    return "staging" if index == 0 else parked_schema(key)


def print_report(conn: Connection, run_id: int) -> None:
    """One run's data-quality report: issues by severity, check and table, with examples."""
    groups = conn.execute(text("""
        SELECT severity, check_name, table_name, count(*) FROM dq_issue
        WHERE ingestion_run_id = :r
        GROUP BY 1, 2, 3 ORDER BY severity, check_name, table_name"""), {"r": run_id}).all()
    print("\nData-quality report")
    if not groups:
        print("  No issues: every check passed and every row reached core.")
    for severity, check, table, n in groups:
        print(f"\n  {severity} {check} in {table}: {n} row(s)")
        for row in conn.execute(text("""
                SELECT source_row, external_id, column_name, value, message FROM dq_issue
                WHERE ingestion_run_id = :r AND severity = :s AND check_name = :c
                  AND table_name = :t
                ORDER BY source_row LIMIT :n"""),
                {"r": run_id, "s": severity, "c": check, "t": table, "n": EXAMPLES}):
            source_row, external_id, column, value, message = row
            where = f"row {source_row} {external_id or ''}".strip()
            what = f"{column}={value!r}: " if column else ""
            print(f"    - {where}: {what}{message}")
        if n > EXAMPLES:
            print(f"    … and {n - EXAMPLES} more")


def print_approvals(conn: Connection) -> None:
    """Approved ACs and tests put back, and any approval that couldn't be."""
    for label, table in (("acceptance criteria", "acceptance_criterion"), ("tests", "test_case")):
        n = conn.execute(text(
            f"SELECT count(*) FROM {table} WHERE origin = 'AI_APPROVED'")).scalar_one()
        print(f"\nApproved AI {label} restored: {n}", end="")
    print()
    for decision, item, requirement in missing_approvals(conn):
        print(f"  ! {item} (decision #{decision}) not restored: {requirement}, or the AC it "
              "verifies, is not in core")


def main() -> None:
    with get_engine().begin() as conn:
        for i, project in enumerate(rebuild(conn)):
            print(f"\n=== {project.key} ===\n")
            print_counts(conn, project.run_id, project.project_id,
                         staging_schema(i, project.key))
            if project.staged.not_supplied:
                # Empty because the source has no such data, not because rows were rejected.
                print("\nNot supplied by this source: " + ", ".join(project.staged.not_supplied))
            if project.staged.unmapped_files:
                print("Files read by no mapping: " + ", ".join(project.staged.unmapped_files))
            print_report(conn, project.run_id)
        print_approvals(conn)
