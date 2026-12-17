"""Item lookups for the reviewer view (W8-01): one record by its ID, with its source row.

Display only. The chain and evidence for a requirement, and the upstream trace for a
test or defect, come from traceability.py; this module only adds the record itself and
the few neighbours the chain queries don't show (a test's runs, a run's test).
"""

from collections.abc import Iterable

from sqlalchemy import Connection, text

# ID prefix -> table. A fixed list, so the table name in the SQL below is never user input.
TABLES = {
    "REQ": "requirement",
    "AC": "acceptance_criterion",
    "TC": "test_case",
    "DEF": "defect",
    "EX": "test_execution",
    "TR": "trace_link",
}

# Internal keys and the raw payload are dropped; the source file and row stay, as the citation.
HIDDEN = ["id", "project_id", "source_file_id", "source_payload"]


def kind_of(item: str) -> str | None:
    prefix = item.split("-", 1)[0]
    return prefix if prefix in TABLES else None


def record(conn: Connection, item: str, project: str) -> dict | None:
    """The row for one ID: its own fields, plus the source file and row it was loaded from."""
    kind = kind_of(item)
    if kind is None:
        return None
    row = conn.execute(text(f"""
        SELECT to_jsonb(x) - CAST(:hidden AS text[]) AS fields, sf.path AS source_file
        FROM {TABLES[kind]} x
        JOIN project p ON p.id = x.project_id AND p.key = :project
        LEFT JOIN source_file sf ON sf.id = x.source_file_id
        WHERE x.external_id = :item"""),
        {"item": item, "project": project, "hidden": HIDDEN}).mappings().first()
    if row is None:
        return None
    # Foreign keys are internal integers; the related IDs are shown by `related` instead.
    fields = {k: v for k, v in row["fields"].items()
              if not k.endswith("_id") and k != "external_id" and v not in (None, "")}
    return {"kind": kind, "fields": fields, "source_file": row["source_file"]}


# The record's direct parents, as (label, external ID). One query per kind.
RELATED = {
    "AC": """SELECT 'Requirement' AS label, r.external_id AS item
             FROM acceptance_criterion a JOIN requirement r ON r.id = a.requirement_id
             WHERE a.external_id = :item""",
    "TC": """SELECT 'Requirement (as filed)' AS label, r.external_id AS item
             FROM test_case t JOIN requirement r ON r.id = t.requirement_id
             WHERE t.external_id = :item""",
    "DEF": """SELECT 'Test' AS label, t.external_id AS item
              FROM defect d JOIN test_case t ON t.id = d.test_case_id WHERE d.external_id = :item
              UNION ALL
              SELECT 'Logged in release', rel.external_id
              FROM defect d JOIN release rel ON rel.id = d.release_id WHERE d.external_id = :item""",
    "EX": """SELECT 'Test' AS label, t.external_id AS item
             FROM test_execution e JOIN test_case t ON t.id = e.test_case_id WHERE e.external_id = :item
             UNION ALL
             SELECT 'Release', rel.external_id
             FROM test_execution e JOIN release rel ON rel.id = e.release_id WHERE e.external_id = :item""",
    "TR": """SELECT 'Requirement' AS label, r.external_id AS item
             FROM trace_link l JOIN requirement r ON r.id = l.requirement_id WHERE l.external_id = :item
             UNION ALL
             SELECT 'Acceptance criterion', a.external_id
             FROM trace_link l JOIN acceptance_criterion a ON a.id = l.acceptance_criterion_id
             WHERE l.external_id = :item
             UNION ALL
             SELECT 'Test', t.external_id
             FROM trace_link l JOIN test_case t ON t.id = l.test_case_id WHERE l.external_id = :item""",
}


def related(conn: Connection, item: str, kind: str) -> list[dict]:
    if kind not in RELATED:
        return []
    return [dict(r) for r in conn.execute(text(RELATED[kind]), {"item": item}).mappings()]


def test_runs(conn: Connection, test: str, project: str) -> list[dict]:
    """Every execution of one test, newest first, with defects raised against the test."""
    return [dict(r) for r in conn.execute(text("""
        SELECT e.external_id AS run, rel.external_id AS release, e.outcome,
               e.executed_at, e.environment, e.build_id
        FROM test_execution e
        JOIN test_case t ON t.id = e.test_case_id
        JOIN project p ON p.id = t.project_id AND p.key = :project
        JOIN release rel ON rel.id = e.release_id
        WHERE t.external_id = :test
        ORDER BY e.executed_at DESC, e.external_id DESC"""),
        {"test": test, "project": project}).mappings()]


test_runs.__test__ = False  # not a pytest test, despite the name


def test_defects(conn: Connection, test: str, project: str) -> list[dict]:
    """Defects raised against one test, most severe first."""
    return [dict(r) for r in conn.execute(text("""
        SELECT d.external_id AS defect, d.severity, d.status, d.summary
        FROM defect d
        JOIN test_case t ON t.id = d.test_case_id
        JOIN project p ON p.id = t.project_id AND p.key = :project
        WHERE t.external_id = :test
        ORDER BY d.severity, d.external_id"""),
        {"test": test, "project": project}).mappings()]


test_defects.__test__ = False


# ID prefix -> (table, human-readable text column). Used to show names alongside bare IDs.
TITLE_COLUMNS = {
    "REQ": ("requirement", "title"),
    "AC": ("acceptance_criterion", "criterion"),
    "TC": ("test_case", "title"),
    "DEF": ("defect", "summary"),
}


def titles(conn: Connection, external_ids: Iterable[str], project: str) -> dict[str, str]:
    """Look up a short human title or summary for any REQ, AC, TC or DEF IDs."""
    by_kind: dict[str, list[str]] = {}
    for ext_id in external_ids:
        kind = kind_of(ext_id) if ext_id else None
        if kind in TITLE_COLUMNS:
            by_kind.setdefault(kind, []).append(ext_id)
    found: dict[str, str] = {}
    for kind, ids in by_kind.items():
        table, col = TITLE_COLUMNS[kind]
        rows = conn.execute(text(f"""
            SELECT x.external_id, x.{col} AS title
            FROM {table} x
            JOIN project p ON p.id = x.project_id AND p.key = :project
            WHERE x.external_id = ANY(:ids)"""),
            {"project": project, "ids": sorted(set(ids))}).mappings()
        for row in rows:
            if row["title"]:
                found[row["external_id"]] = row["title"]
    return found
