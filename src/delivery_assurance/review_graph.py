"""Approved candidates in the traceability graph (W5-04, decision D2).

An approval becomes an acceptance_criterion row with origin AI_APPROVED. That
row is derived data: review_decision is the record. So the same INSERT runs in
two places:
  - review.approve, for one decision, in the approval's own transaction;
  - rebuild-db, for every approval, because a rebuild drops and reloads core.

The row sits next to the AC it rewrites (D3): the original keeps its tests and
trace links. The new one has none until W5-03, so coverage reports it as an
AC without tests, which is true.
"""

from sqlalchemy import Connection, text

from delivery_assurance.llm.usage import UsageBase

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
    UsageBase.metadata.create_all(conn, checkfirst=True)
    return conn.execute(text(MATERIALIZE), {"decision_id": decision_id}).rowcount


def missing_approvals(conn: Connection) -> list[tuple[int, str, str]]:
    """Approvals with no AC row: their requirement is no longer in core.
    (decision id, AC external ID, requirement), so a rebuild can say so."""
    return conn.execute(text("""
        SELECT d.id, d.external_id, d.requirement FROM review_decision d
        WHERE d.action = 'APPROVE' AND NOT EXISTS (
            SELECT 1 FROM acceptance_criterion x WHERE x.review_decision_id = d.id)
        ORDER BY d.id""")).all()
