"""Traceability queries (W2-03). Decision SQL lives in sql/*.sql (ADR 0001).

Python here only loads a query, runs it and shapes the rows. It never decides
anything the SQL could decide.
"""

import sys
from pathlib import Path

from sqlalchemy import Connection, text

from delivery_assurance.db import get_engine

SQL_DIR = Path(__file__).parent / "sql"


def run_sql(conn: Connection, name: str, **params) -> list[dict]:
    """Run sql/<name>.sql with bound parameters; return rows as plain dicts."""
    query = text((SQL_DIR / f"{name}.sql").read_text())
    return [dict(row) for row in conn.execute(query, params).mappings()]


def requirement_chain(conn: Connection, requirement: str,
                      project: str = "REFERENCE") -> list[dict]:
    """The coverage path for one requirement, one row per (AC, test) pair."""
    return run_sql(conn, "requirement_chain", requirement=requirement, project=project)


def requirement_evidence(conn: Connection, requirement: str,
                         project: str = "REFERENCE") -> list[dict]:
    """Runs and defects for each test linked to one requirement, one row per test."""
    return run_sql(conn, "requirement_evidence", requirement=requirement, project=project)


def trace_upstream(conn: Connection, item: str, project: str = "REFERENCE") -> list[dict]:
    """From a test (TC-…) or defect (DEF-…) up to its requirement(s) and releases."""
    return run_sql(conn, "trace_upstream", item=item, project=project)


def requirement_gaps(conn: Connection, release: str | None = None,
                     project: str = "REFERENCE") -> list[dict]:
    """In-scope requirements with no ACTIVE test, per release (all releases if None)."""
    return run_sql(conn, "requirement_gaps", release=release, project=project)


def ac_gaps(conn: Connection, release: str | None = None,
            project: str = "REFERENCE") -> list[dict]:
    """APPROVED ACs with no ACTIVE test (GAP) and DRAFT ACs (NOT_READY)."""
    return run_sql(conn, "ac_gaps", release=release, project=project)


def test_hygiene(conn: Connection, project: str = "REFERENCE") -> list[dict]:
    """Orphan tests and non-ACTIVE tests that still have an ACTIVE link."""
    return run_sql(conn, "test_hygiene", project=project)


test_hygiene.__test__ = False  # not a pytest test, despite the name


if __name__ == "__main__":
    # `uv run python -m delivery_assurance.traceability REQ-001`
    with get_engine().connect() as conn:
        rows = requirement_chain(conn, sys.argv[1])
    if not rows:
        sys.exit(f"{sys.argv[1]} not found")
    columns = list(rows[0])
    print(" | ".join(columns))
    for row in rows:
        print(" | ".join(str(row[c] or "-") for c in columns))
