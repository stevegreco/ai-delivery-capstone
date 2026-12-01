-- Requirements with a coverage gap, per release (decisions D1–D3, W2-03).
-- D1: a requirement is covered when at least one ACTIVE test is linked to it by an
--     ACTIVE trace link. NEEDS_REVIEW tests don't count.
-- D2: every in-scope requirement with a gap is listed, tagged with priority and
--     release_blocking so the reader (and W2-04) can rank them.
-- D3: :release is optional. NULL means all releases; rows are grouped by release.
SELECT rel.external_id AS release, r.external_id AS requirement, r.priority,
       rs.release_blocking, r.title,
       count(DISTINCT t.id) AS linked_tests,     -- any status, to tell "none" from "none active"
       count(DISTINCT t.id) FILTER (WHERE t.status = 'ACTIVE' AND l.status = 'ACTIVE')
           AS active_tests
FROM release_scope rs
JOIN release rel ON rel.id = rs.release_id
JOIN requirement r ON r.id = rs.requirement_id
JOIN project p ON p.id = r.project_id AND p.key = :project
LEFT JOIN trace_link l ON l.requirement_id = r.id
LEFT JOIN test_case t ON t.id = l.test_case_id
WHERE rs.in_scope
  AND (CAST(:release AS text) IS NULL OR rel.external_id = :release)
GROUP BY rel.external_id, r.id, r.external_id, r.priority, rs.release_blocking, r.title
HAVING count(DISTINCT t.id) FILTER (WHERE t.status = 'ACTIVE' AND l.status = 'ACTIVE') = 0
ORDER BY release, rs.release_blocking DESC, r.priority, requirement;
