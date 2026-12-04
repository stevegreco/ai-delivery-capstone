"""Transactions-and-checks playground. Every demo runs inside a transaction that
is rolled back at the end, so the database is never changed.

    uv run python learn/play/transactions.py              # all demos
    uv run python learn/play/transactions.py --demo bad   # one demo: rollback | check | fk | bad

bad: reruns the project's own load -> checks -> promote pipeline with three
rows deliberately broken in staging, shows where each one went, then rolls
the whole rebuild back.
"""

import argparse

from sqlalchemy import text

from delivery_assurance.checks import run_checks
from delivery_assurance.db import get_engine
from delivery_assurance.promote import promote
from delivery_assurance.staging import load_staging

COUNTS = """SELECT (SELECT count(*) FROM test_case) AS tests, (SELECT count(*) FROM trace_link) AS links,
                   (SELECT count(*) FROM test_execution) AS runs, (SELECT count(*) FROM defect) AS defects,
                   (SELECT count(*) FROM acceptance_criterion) AS acs"""


def show_counts(conn, label: str) -> None:
    c = conn.execute(text(COUNTS)).mappings().one()
    print(f"  {label:<34} " + ", ".join(f"{k} {v}" for k, v in c.items()))


def rollback_demo(conn) -> None:
    print("\nrollback: delete every defect, look, then roll back")
    n = lambda: conn.execute(text("SELECT count(*) FROM defect")).scalar_one()
    print(f"  before:                 {n()} defects")
    conn.execute(text("DELETE FROM defect"))
    print(f"  inside the transaction: {n()} defects")
    conn.rollback()
    print(f"  after ROLLBACK:         {n()} defects")


def try_sql(conn, label: str, sql: str) -> None:
    print(f"\n{label}\n  {sql}")
    try:
        conn.execute(text(sql))
        print("  accepted (unexpected)")
    except Exception as e:  # the database refuses: show its own message
        print(f"  REFUSED: {str(e.orig).splitlines()[0]}")
    conn.rollback()


def bad_rows_demo(conn) -> None:
    print("\nbad: rebuild with three broken rows, then roll it all back")
    show_counts(conn, "core before:")
    load_staging(conn)
    conn.execute(text("UPDATE staging.test_cases SET requirement_id = 'REQ-999' WHERE test_case_id = 'TC-0009'"))
    conn.execute(text("UPDATE staging.defects SET severity = 'S9' WHERE defect_id = 'DEF-0001'"))
    conn.execute(text("UPDATE staging.acceptance_criteria SET status = 'APPROVD' WHERE acceptance_criterion_id = 'AC-0017'"))
    print("  broke: TC-0009 -> REQ-999 (doesn't exist), DEF-0001 severity S9, AC-0017 status APPROVD")
    run_checks(conn)
    promote(conn)
    show_counts(conn, "core after the broken rebuild:")
    print("  dq_issue (where the rejected rows went):")
    for r in conn.execute(text("""SELECT severity, check_name, table_name, external_id, message
                                  FROM dq_issue ORDER BY severity, check_name, external_id""")):
        print(f"    {r.severity:<7} {r.check_name:<22} {r.table_name:<20} {r.external_id or '':<10} {r.message}")
    conn.rollback()
    show_counts(conn, "core after ROLLBACK:")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", choices=["rollback", "check", "fk", "bad"])
    a = ap.parse_args()
    with get_engine().connect() as conn:
        if a.demo in (None, "rollback"):
            rollback_demo(conn)
        if a.demo in (None, "check"):
            try_sql(conn, "check: mark a human AC as AI-suggested without naming the model",
                    "UPDATE acceptance_criterion SET origin = 'AI_SUGGESTED' WHERE external_id = 'AC-0001'")
        if a.demo in (None, "fk"):
            try_sql(conn, "fk: point a test at a requirement that doesn't exist",
                    "UPDATE test_case SET requirement_id = 999999 WHERE external_id = 'TC-0001'")
        if a.demo in (None, "bad"):
            bad_rows_demo(conn)
        conn.rollback()
    print()


if __name__ == "__main__":
    main()
