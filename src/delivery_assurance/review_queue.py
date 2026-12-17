"""What waits for review, and what was decided (W8-05). Read-only.

The command line (review_cli.py) and the web pages (web/reviews.py) both list from here,
so they always show the same drafts. The rules about what may be approved stay in
review.py and review_tests.py.

By default only each AC's latest generation run is listed: an older run was replaced.
Tests stored as EVAL (golden scoring) never need a review and are left out.
"""

import re
from collections.abc import Sequence

from sqlalchemy import Connection, RowMapping, text

from delivery_assurance.traceability import run_sql

ITEM = re.compile(r"([Tt]?)(\d{1,9})")


def parse_item(s: str) -> tuple[str, int]:
    """'78' -> ('ac', 78); 'T12' -> ('test', 12)."""
    m = ITEM.fullmatch(s)
    if not m:
        raise ValueError(f"{s!r}: use 78 for an AC candidate, T12 for a test")
    return ("test" if m[1] else "ac"), int(m[2])


def item_ref(kind: str, id_: int) -> str:
    return f"T{id_}" if kind == "test" else str(id_)


def test_rows(conn: Connection, status: str = "DRAFT", ac: str | None = None,
              all_runs: bool = False) -> Sequence[RowMapping]:
    return conn.execute(text("""
        WITH latest AS (SELECT project, source_ac, max(grounded_output_id) AS run
                        FROM test_candidate WHERE status <> 'EVAL' GROUP BY project, source_ac)
        SELECT c.id, c.source_ac, c.test_type
        FROM test_candidate c
        JOIN latest l ON l.project = c.project AND l.source_ac = c.source_ac
        WHERE (:all_runs OR c.grounded_output_id = l.run) AND c.status <> 'EVAL'
          AND (:status = 'ALL' OR c.status = :status)
          AND (CAST(:ac AS text) IS NULL OR c.source_ac = :ac)
        ORDER BY c.source_ac, c.grounded_output_id, c.position"""),
        {"all_runs": all_runs, "status": status, "ac": ac}).mappings().all()


test_rows.__test__ = False  # not a pytest test, despite the name


def ac_rows(conn: Connection, status: str = "DRAFT", ac: str | None = None,
            all_runs: bool = False) -> Sequence[RowMapping]:
    return conn.execute(text("""
        WITH latest AS (SELECT project, source_ac, max(grounded_output_id) AS run
                        FROM ac_candidate GROUP BY project, source_ac)
        SELECT c.id, c.source_ac, c.requirement, c.position, c.check_status,
               coalesce(c.classifier_label, '-') AS label, c.status, c.then,
               jsonb_array_length(coalesce(g.answer->'open_questions', '[]')) AS questions,
               EXISTS (SELECT 1 FROM review_decision d WHERE d.candidate_id = c.id
                       AND d.action = 'EDIT') AS edited
        FROM ac_candidate c
        JOIN grounded_output g ON g.id = c.grounded_output_id
        JOIN latest l ON l.project = c.project AND l.source_ac = c.source_ac
        WHERE (:all_runs OR c.grounded_output_id = l.run)
          AND (:status = 'ALL' OR c.status = :status)
          AND (CAST(:ac AS text) IS NULL OR c.source_ac = :ac)
        ORDER BY c.source_ac, c.grounded_output_id, c.position"""),
        {"all_runs": all_runs, "status": status, "ac": ac}).mappings().all()


def requirement_standing(conn: Connection, project: str) -> dict[str, dict]:
    """Each requirement's title, priority and releases, and the releases it blocks because it
    has no active test. The last part is the readiness rule itself (W2-04), not a copy of it."""
    rows = conn.execute(text("""
        SELECT r.external_id, r.title, r.priority,
               coalesce(array_agg(rel.external_id ORDER BY rel.external_id)
                        FILTER (WHERE rs.in_scope), '{}') AS releases
        FROM requirement r
        JOIN project p ON p.id = r.project_id AND p.key = :project
        LEFT JOIN release_scope rs ON rs.requirement_id = r.id
        LEFT JOIN release rel ON rel.id = rs.release_id
        GROUP BY r.external_id, r.title, r.priority"""), {"project": project}).mappings()
    standing = {r["external_id"]: {**r, "blocks": []} for r in rows}
    for release in run_sql(conn, "releases", project=project):
        for gap in run_sql(conn, "readiness/uncovered", release=release["release"], project=project):
            if gap["rule"] == "UNCOVERED_BLOCKING":
                standing[gap["requirement"]]["blocks"].append(release["release"])
    return standing


def decisions(conn: Connection, item: tuple[str, int] | None = None) -> Sequence[RowMapping]:
    """Every decision, newest first; or only those on one item."""
    kind, id_ = item or (None, None)
    return conn.execute(text("""
        SELECT id, decided_at, action, reviewer, check_status, note, diff, external_id,
               requirement, requirement_version, candidate_id, test_candidate_id,
               coalesce(before->>'title', before->>'then') AS headline
        FROM review_decision
        WHERE CAST(:id AS integer) IS NULL
           OR (:kind = 'ac' AND candidate_id = :id) OR (:kind = 'test' AND test_candidate_id = :id)
        ORDER BY id DESC"""), {"id": id_, "kind": kind}).mappings().all()


def stale_approvals(conn: Connection) -> Sequence[RowMapping]:
    """Approvals whose requirement has a different version now (W5-04, D8). current_version is
    None when the requirement is gone. Only versions are compared: whether a recorded change
    should also count, and what to do about a stale approval, is W6-01's decision."""
    return conn.execute(text("""
        SELECT d.id, d.external_id, d.candidate_id, d.test_candidate_id, d.requirement,
               d.requirement_version, r.version AS current_version, d.reviewer, d.decided_at
        FROM review_decision d
        LEFT JOIN ac_candidate c ON c.id = d.candidate_id
        LEFT JOIN test_candidate t ON t.id = d.test_candidate_id
        JOIN project p ON p.key = coalesce(c.project, t.project)
        LEFT JOIN requirement r ON r.project_id = p.id AND r.external_id = d.requirement
        WHERE d.action = 'APPROVE'
          AND r.version IS DISTINCT FROM d.requirement_version
        ORDER BY d.id""")).mappings().all()
