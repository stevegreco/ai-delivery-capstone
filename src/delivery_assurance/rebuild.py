"""One command to rebuild the database from the reference CSVs: `uv run rebuild-db`.

Staging load, checks and promotion run in ONE transaction: if anything fails,
the database is left exactly as it was. Running it twice gives the same result.
"""

from sqlalchemy import Connection, text

from delivery_assurance.checks import run_checks
from delivery_assurance.db import get_engine
from delivery_assurance.promote import print_counts, promote
from delivery_assurance.review_graph import materialize, materialize_tests, missing_approvals
from delivery_assurance.staging import load_staging

EXAMPLES = 5  # issue rows shown per check in the report


def rebuild(conn: Connection) -> None:
    load_staging(conn)
    run_checks(conn)
    promote(conn)
    # Approved AI rows are derived from review_decision, which survives the
    # reload; put them back (W5-04, D2).
    materialize(conn)
    materialize_tests(conn)   # after the ACs they verify (W5-03)
    # clock_timestamp(), not now(): now() is frozen at the start of the transaction.
    conn.execute(text("UPDATE ingestion_run SET finished_at = clock_timestamp()"))


def print_report(conn: Connection) -> None:
    """Data-quality report: issues grouped by severity, check and table, with examples."""
    groups = conn.execute(text("""
        SELECT severity, check_name, table_name, count(*) FROM dq_issue
        GROUP BY 1, 2, 3 ORDER BY severity, check_name, table_name""")).all()
    print("\nData-quality report")
    if not groups:
        print("  No issues: every check passed and every row reached core.")
    for severity, check, table, n in groups:
        print(f"\n  {severity} {check} in {table}: {n} row(s)")
        for row in conn.execute(text("""
                SELECT source_row, external_id, column_name, value, message FROM dq_issue
                WHERE severity = :s AND check_name = :c AND table_name = :t
                ORDER BY source_row LIMIT :n"""),
                {"s": severity, "c": check, "t": table, "n": EXAMPLES}):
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
        rebuild(conn)
        print_counts(conn)
        print_approvals(conn)
        print_report(conn)
