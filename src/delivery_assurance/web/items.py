"""Item lookups for the reviewer view (W8-01): one record by its ID, with its source row.

Display only. The chain and evidence for a requirement, and the upstream trace for a
test or defect, come from traceability.py; this module only adds the record itself and
the few neighbours the chain queries don't show (a test's runs, a run's test).
"""

import re
from collections.abc import Iterable
from urllib.parse import quote

from sqlalchemy import Connection, text

# Kind -> table. A fixed list, so the table name in the SQL below is never user input. The kind
# comes from the table a row is in, never from its ID: only the reference project's IDs start
# with these prefixes (COM-146 is a requirement and COM-151 a defect).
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

KINDS = " UNION ALL ".join(
    f"SELECT '{kind}' AS kind, x.external_id AS id FROM {table} x "
    "WHERE x.project_id = (SELECT id FROM project WHERE key = :project) AND x.external_id = ANY(:ids)"
    for kind, table in TABLES.items())


def kinds(conn: Connection, ids: Iterable[str], project: str) -> dict[str, str]:
    """What each ID is in this project. IDs it doesn't have are left out."""
    rows = conn.execute(text(KINDS), {"project": project, "ids": sorted({i for i in ids if i})})
    return {r.id: r.kind for r in rows}


# What an ID looks like inside a sentence: it starts with a letter and ends with a digit, as in
# R27.01, REQ-117 or TC-G0001. A match is only a candidate; `named_in` keeps the IDs that exist.
ID_IN_TEXT = re.compile(r"\b[A-Z][\w.-]*\d\b")


def named_in(conn: Connection, question: str, project: str) -> list[dict]:
    """The project's own records a question names, in the order it names them. No AI: an ID is
    looked up, never guessed."""
    ids = list(dict.fromkeys(ID_IN_TEXT.findall(question.upper())))
    rows = kinds(conn, ids, project)
    for table, kind in (("release", "RELEASE"), ("requirement_change", "CR")):
        rows |= {i: kind for i in conn.execute(text(
            f"SELECT x.external_id FROM {table} x JOIN project p ON p.id = x.project_id AND p.key = :project "
            "WHERE x.external_id = ANY(:ids)"), {"project": project, "ids": ids}).scalars()}
    named = titles(conn, rows, project)
    return [{"id": i, "kind": rows[i], "title": named.get(i, "")} for i in ids if i in rows]


def own_page(conn: Connection, item: str, project: str) -> str | None:
    """The path of a release or a change, which have pages of their own."""
    for table, path in (("release", "/releases/"), ("requirement_change", "/changes/")):
        if conn.execute(text(f"SELECT 1 FROM {table} x JOIN project p ON p.id = x.project_id AND p.key = :project "
                             "WHERE x.external_id = :item"), {"project": project, "item": item}).first():
            return path + quote(item)
    return None


def record(conn: Connection, item: str, project: str) -> dict | None:
    """The row for one ID: its own fields, plus the source file and row it was loaded from."""
    kind = kinds(conn, [item], project).get(item)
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


# The record's direct parents, as (label, external ID). One query per kind; each finds the
# record within the project first (CTE `x`), since external IDs are unique only per project.
def _scoped(table: str) -> str:
    return f"""WITH x AS (SELECT s.* FROM {table} s
                         JOIN project p ON p.id = s.project_id AND p.key = :project
                         WHERE s.external_id = :item)"""


RELATED = {
    "AC": _scoped("acceptance_criterion") + """
             SELECT 'Requirement' AS label, r.external_id AS item
             FROM x JOIN requirement r ON r.id = x.requirement_id""",
    "TC": _scoped("test_case") + """
             SELECT 'Requirement (as filed)' AS label, r.external_id AS item
             FROM x JOIN requirement r ON r.id = x.requirement_id""",
    "DEF": _scoped("defect") + """
              SELECT 'Test' AS label, t.external_id AS item
              FROM x JOIN test_case t ON t.id = x.test_case_id
              UNION ALL
              SELECT 'Logged in release', rel.external_id
              FROM x JOIN release rel ON rel.id = x.release_id""",
    "EX": _scoped("test_execution") + """
             SELECT 'Test' AS label, t.external_id AS item
             FROM x JOIN test_case t ON t.id = x.test_case_id
             UNION ALL
             SELECT 'Release', rel.external_id
             FROM x JOIN release rel ON rel.id = x.release_id""",
    "TR": _scoped("trace_link") + """
             SELECT 'Requirement' AS label, r.external_id AS item
             FROM x JOIN requirement r ON r.id = x.requirement_id
             UNION ALL
             SELECT 'Acceptance criterion', a.external_id
             FROM x JOIN acceptance_criterion a ON a.id = x.acceptance_criterion_id
             UNION ALL
             SELECT 'Test', t.external_id
             FROM x JOIN test_case t ON t.id = x.test_case_id""",
}


def related(conn: Connection, item: str, kind: str, project: str) -> list[dict]:
    if kind not in RELATED:
        return []
    return [dict(r) for r in conn.execute(text(RELATED[kind]),
                                          {"item": item, "project": project}).mappings()]


def story(conn: Connection, requirement: str, project: str) -> dict | None:
    """A requirement's first user story, and how many it has (Set C has several each)."""
    row = conn.execute(text("""
        SELECT s.external_id AS id, s.story, s.status, count(*) OVER () AS total FROM user_story s
        JOIN requirement r ON r.id = s.requirement_id
        JOIN project p ON p.id = r.project_id AND p.key = :project
        WHERE r.external_id = :requirement ORDER BY s.external_id LIMIT 1"""),
        {"requirement": requirement, "project": project}).mappings().first()
    return dict(row) if row else None


def clearer(conn: Connection, ac: str, project: str) -> str | None:
    """The criterion a person approved as a clearer version of this one, if any."""
    return conn.execute(text("""
        SELECT d.external_id FROM review_decision d JOIN ac_candidate c ON c.id = d.candidate_id
        WHERE c.project = :project AND c.source_ac = :ac AND d.action = 'APPROVE' ORDER BY d.id DESC LIMIT 1"""),
        {"project": project, "ac": ac}).scalar()


def trail(conn: Connection, requirement: str, chain: list[dict], project: str) -> dict:
    """How far the evidence for a requirement goes, counted from its chain. A test counts as
    active the way the coverage query counts it: an ACTIVE test on an ACTIVE link."""
    acs = {r["ac"]: r["ac_status"] for r in chain if r["ac"]}
    tests: dict[str, bool] = {}
    for r in chain:
        if r["test"]:
            tests[r["test"]] = tests.get(r["test"], False) or (
                r["test_status"] == "ACTIVE" and r["link_status"] == "ACTIVE")
    defects = [dict(r) for r in conn.execute(text("""
        SELECT d.external_id AS defect, d.severity, d.status FROM defect d
        JOIN requirement r ON r.id = d.requirement_id
        JOIN project p ON p.id = r.project_id AND p.key = :project
        WHERE r.external_id = :requirement AND d.status IN ('OPEN', 'IN_PROGRESS')
        ORDER BY d.severity, d.external_id"""), {"requirement": requirement, "project": project}).mappings()]
    return {"acs": list(acs), "approved": [a for a, status in acs.items() if status == "APPROVED"],
            "tests": list(tests), "active": [t for t, active in tests.items() if active],
            "defects": defects, "story": story(conn, requirement, project)}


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
        ORDER BY e.executed_at DESC NULLS LAST, e.external_id DESC"""),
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


# Kind -> (table, human-readable text column). Used to show names alongside bare IDs.
TITLE_COLUMNS = {
    "REQ": ("requirement", "title"),
    "AC": ("acceptance_criterion", "criterion"),
    "TC": ("test_case", "title"),
    "DEF": ("defect", "summary"),
}


def titles(conn: Connection, external_ids: Iterable[str], project: str) -> dict[str, str]:
    """Look up a short human title or summary for any REQ, AC, TC or DEF IDs."""
    by_kind: dict[str, list[str]] = {}
    for ext_id, kind in kinds(conn, external_ids, project).items():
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
