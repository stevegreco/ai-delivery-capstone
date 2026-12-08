-- Coverage by priority for one release (W8-01). Same definition as requirement_gaps (D1):
-- a requirement is covered when at least one ACTIVE test is linked by an ACTIVE trace link.
-- One row per priority: in-scope requirements, how many are covered, how many release-blocking
-- ones are not.
WITH per_requirement AS (
    SELECT r.priority, rs.release_blocking,
           bool_or(t.status = 'ACTIVE' AND l.status = 'ACTIVE') IS TRUE AS covered
    FROM release_scope rs
    JOIN release rel   ON rel.id = rs.release_id
    JOIN requirement r ON r.id = rs.requirement_id
    JOIN project p     ON p.id = r.project_id AND p.key = :project
    LEFT JOIN trace_link l ON l.requirement_id = r.id
    LEFT JOIN test_case t  ON t.id = l.test_case_id
    WHERE rs.in_scope AND rel.external_id = :release
    GROUP BY r.id, r.priority, rs.release_blocking
)
SELECT priority,
       count(*)                                          AS in_scope,
       count(*) FILTER (WHERE covered)                   AS covered,
       count(*) FILTER (WHERE NOT covered)               AS uncovered,
       count(*) FILTER (WHERE NOT covered AND release_blocking) AS uncovered_blocking
FROM per_requirement
GROUP BY priority
ORDER BY priority;
