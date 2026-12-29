-- Acceptance-criterion gaps for in-scope requirements (decision D4, W2-03).
--   GAP        an APPROVED AC with no ACTIVE test behind an ACTIVE link
--   NOT_READY  a DRAFT AC: not agreed yet, so not counted as a gap. Listed with its
--              active test count, because some drafts already have tests (e.g. AC-0002).
-- :release is optional, as in requirement_gaps.
SELECT rel.external_id AS release, r.external_id AS requirement, r.priority,
       a.external_id AS ac, a.status AS ac_status,
       CASE WHEN a.status = 'APPROVED' THEN 'GAP' ELSE 'NOT_READY' END AS category,
       count(DISTINCT t.id) FILTER (WHERE t.status = 'ACTIVE' AND l.status = 'ACTIVE')
           AS active_tests
FROM release_scope rs
JOIN release rel ON rel.id = rs.release_id
JOIN requirement r ON r.id = rs.requirement_id
JOIN project p ON p.id = r.project_id AND p.key = :project
JOIN acceptance_criterion a ON a.requirement_id = r.id
LEFT JOIN trace_link l ON l.acceptance_criterion_id = a.id
LEFT JOIN test_case t ON t.id = l.test_case_id
WHERE rs.in_scope AND a.status <> 'SUPERSEDED'   -- replaced by newer criteria (W8-27)
  AND (CAST(:release AS text) IS NULL OR rel.external_id = :release)
GROUP BY rel.external_id, r.external_id, r.priority, a.external_id, a.status
HAVING a.status = 'DRAFT'
    OR count(DISTINCT t.id) FILTER (WHERE t.status = 'ACTIVE' AND l.status = 'ACTIVE') = 0
ORDER BY release, category, r.priority, requirement, ac;
