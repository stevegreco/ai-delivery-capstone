"""Approved candidates in the traceability graph (W5-04, decision D2).

An approval becomes an acceptance_criterion row with origin AI_APPROVED. That
row is derived data: review_decision is the record. So the same INSERT runs in
two places:
  - review.approve, for one decision, in the approval's own transaction;
  - rebuild-db, for every approval, because a rebuild drops and reloads core.

The row sits next to the AC it rewrites (D3): the original keeps its tests and
trace links. The new one has none until W5-03, so coverage reports it as an
AC without tests, which is true.

An approved test (W5-03) becomes two rows that only exist together: an ACTIVE
test_case and the ACTIVE trace_link from its AC. ACs go in first, because a test
may verify an AC that was itself generated and approved.
"""

from sqlalchemy import Connection, text

from delivery_assurance.review_decision import ensure_review_tables

# Reads only from review_decision and the tables it leads to, so every row it
# writes names its decision (the ai_has_review CHECK enforces that too).
# The criterion text matches ac_generation.Candidate.text.
MATERIALIZE = """
    INSERT INTO acceptance_criterion (project_id, external_id, requirement_id, criterion,
        criterion_type, status, origin, created_by, created_at, model, prompt_version,
        approved_by, approved_at, review_decision_id)
    SELECT p.id, d.external_id, r.id,
        'Given ' || (d.after->>'given') || ', when ' || (d.after->>'when')
            || ', then ' || (d.after->>'then') || '.',
        src.criterion_type, 'APPROVED', 'AI_APPROVED', 'gen-ac', c.created_at,
        lc.model, g.prompt_version, d.reviewer, d.decided_at, d.id
    FROM review_decision d
    JOIN ac_candidate c     ON c.id = d.candidate_id
    JOIN grounded_output g  ON g.id = c.grounded_output_id
    JOIN llm_call lc        ON lc.id = g.answer_call_id
    JOIN project p          ON p.key = c.project
    JOIN requirement r      ON r.project_id = p.id AND r.external_id = c.requirement
    LEFT JOIN acceptance_criterion src ON src.project_id = p.id
                                      AND src.external_id = c.source_ac
    WHERE d.item_type = 'ac_candidate' AND d.action = 'APPROVE'
      AND (CAST(:decision_id AS integer) IS NULL OR d.id = :decision_id)
      AND NOT EXISTS (SELECT 1 FROM acceptance_criterion x WHERE x.review_decision_id = d.id)
    ORDER BY d.id"""


def materialize(conn: Connection, decision_id: int | None = None) -> int:
    """Insert approved ACs not yet in core (one decision, or all). Returns rows added."""
    ensure_review_tables(conn)
    return conn.execute(text(MATERIALIZE), {"decision_id": decision_id}).rowcount


# One statement, so a test never exists without its link. The AC must still be APPROVED:
# the INNER JOIN leaves the test out if it isn't, and missing_approvals reports it.
MATERIALIZE_TESTS = """
    WITH approved AS (
        SELECT d.id AS decision_id, d.external_id, d.after, d.reviewer, d.decided_at,
               c.created_at, lc.model, g.prompt_version, p.id AS project_id,
               r.id AS requirement_id, r.domain, a.id AS ac_id
        FROM review_decision d
        JOIN test_candidate c   ON c.id = d.test_candidate_id
        JOIN grounded_output g  ON g.id = c.grounded_output_id
        JOIN llm_call lc        ON lc.id = g.answer_call_id
        JOIN project p          ON p.key = c.project
        JOIN requirement r      ON r.project_id = p.id AND r.external_id = c.requirement
        JOIN acceptance_criterion a ON a.project_id = p.id AND a.external_id = c.source_ac
                                   AND a.requirement_id = r.id AND a.status = 'APPROVED'
        WHERE d.action = 'APPROVE'
          AND (CAST(:decision_id AS integer) IS NULL OR d.id = :decision_id)
          AND NOT EXISTS (SELECT 1 FROM test_case x WHERE x.review_decision_id = d.id)
    ), tests AS (
        INSERT INTO test_case (project_id, external_id, requirement_id, domain, title, test_type,
            preconditions, steps, expected_result, automation_status, status, origin, created_by,
            created_at, model, prompt_version, approved_by, approved_at, review_decision_id)
        SELECT project_id, external_id, requirement_id, domain, after->>'title',
            after->>'test_type', after->>'preconditions',
            (SELECT string_agg(n || '. ' || step, '; ' ORDER BY n)
             FROM jsonb_array_elements_text(after->'steps') WITH ORDINALITY s(step, n)),
            (after->>'expected_result') || coalesce(
                ' (HTTP ' || (after->>'expected_status') || ' from ' || (after->>'endpoint') || ')', ''),
            'CANDIDATE', 'ACTIVE', 'AI_APPROVED', 'gen-tests', created_at, model, prompt_version,
            reviewer, decided_at, decision_id
        FROM approved ORDER BY decision_id
        RETURNING id, review_decision_id
    )
    INSERT INTO trace_link (project_id, external_id, requirement_id, acceptance_criterion_id,
        test_case_id, link_type, status, origin, created_by, created_at, model, prompt_version,
        approved_by, approved_at, review_decision_id)
    SELECT a.project_id, 'TR' || substr(a.external_id, 3), a.requirement_id, a.ac_id, t.id,
        'VERIFIES', 'ACTIVE', 'AI_APPROVED', 'gen-tests', a.created_at, a.model, a.prompt_version,
        a.reviewer, a.decided_at, a.decision_id
    FROM approved a JOIN tests t ON t.review_decision_id = a.decision_id"""


def materialize_tests(conn: Connection, decision_id: int | None = None) -> int:
    """Insert approved tests and their links not yet in core. Returns tests added."""
    ensure_review_tables(conn)
    return conn.execute(text(MATERIALIZE_TESTS), {"decision_id": decision_id}).rowcount


def missing_approvals(conn: Connection) -> list[tuple[int, str, str]]:
    """Approvals with no row in core: their requirement is gone or, for a test, its AC
    is gone or no longer APPROVED. (decision id, external ID, requirement)."""
    return conn.execute(text("""
        SELECT d.id, d.external_id, d.requirement FROM review_decision d
        WHERE d.action = 'APPROVE' AND NOT EXISTS (
            SELECT 1 FROM acceptance_criterion x WHERE x.review_decision_id = d.id)
          AND NOT EXISTS (SELECT 1 FROM test_case x WHERE x.review_decision_id = d.id)
        ORDER BY d.id""")).all()
