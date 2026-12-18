"""Change impact and stale tests (W6-01): what a requirement change reaches, and what to do.

requirement_changes.csv is the source of truth (D1). The traversal and its rules are
hand-written SQL in sql/impact/ (ADR 0001); Python here only runs the queries and shapes
the rows. No LLM: every answer here is a query.
"""

from sqlalchemy import Connection

from delivery_assurance.traceability import run_sql


def impacted_items(conn: Connection, change_ids: list[str] | None = None,
                   what_if: tuple[str, str] | None = None,
                   project: str = "REFERENCE") -> list[dict]:
    """One row per (change, impacted item). what_if=(change_type, domain) analyses a
    hypothetical change on every requirement in that domain instead of the table (D8)."""
    wi_type, wi_domain = what_if or (None, None)
    return run_sql(conn, "impact/impacted_items", project=project, change_ids=change_ids,
                   what_if_type=wi_type, what_if_domain=wi_domain)


def doc07_conflicts(conn: Connection, project: str = "REFERENCE") -> list[dict]:
    """Doc 07's impact table row by row against the CSV; agrees=False is a data conflict (D1)."""
    return run_sql(conn, "impact/doc07_conflicts", project=project)


def stale_tests(conn: Connection, release: str | None = None,
                project: str = "REFERENCE") -> list[dict]:
    """Tests whose last PASS predates their requirement's version or an agreed change (D4)."""
    return run_sql(conn, "impact/stale_tests", project=project, release=release)
