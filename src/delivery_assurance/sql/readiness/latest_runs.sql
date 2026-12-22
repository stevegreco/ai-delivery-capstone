-- Readiness rule: the latest run in this release didn't pass (W2-04).
-- Doc 05 §4: readiness must consider recent execution results, not coverage alone.
-- Scope: ACTIVE tests on ACTIVE links for in-scope P0/P1 requirements.
--   R5: only runs recorded in this release count. No run here means NOT_RUN.
-- FAIL, BLOCKED and NOT_RUN all give REVIEW_REQUIRED: a human must look at them.
-- (Doc 05 §6: reruns don't erase failure history; earlier runs stay in the evidence query.)
WITH rel AS (
    SELECT rel.id FROM release rel JOIN project p ON p.id = rel.project_id AND p.key = :project
    WHERE rel.external_id = :release
),
tests AS (
    SELECT DISTINCT r.external_id AS requirement, r.priority, t.id, t.external_id AS test
    FROM rel
    JOIN release_scope rs ON rs.release_id = rel.id AND rs.in_scope
    JOIN requirement r ON r.id = rs.requirement_id AND r.priority IN ('P0', 'P1')
    JOIN trace_link l ON l.requirement_id = r.id AND l.status = 'ACTIVE'
    JOIN test_case t ON t.id = l.test_case_id AND t.status = 'ACTIVE'
)
SELECT 'LATEST_RUN_' || COALESCE(latest.outcome, 'NOT_RUN') AS rule,
       'REVIEW_REQUIRED' AS impact,
       tests.requirement, tests.priority, tests.test AS item,
       'Latest run of ' || tests.test || ' in this release: '
           || COALESCE(latest.outcome || ' (' || COALESCE(latest.environment, 'environment not given')
                       || ', build ' || COALESCE(latest.build_id, '?') || ')', 'no run recorded') AS detail,
       array_remove(ARRAY[tests.test, latest.external_id], NULL) AS evidence
FROM tests
CROSS JOIN rel
LEFT JOIN LATERAL (
    SELECT e.external_id, e.outcome, e.environment, e.build_id
    FROM test_execution e
    WHERE e.test_case_id = tests.id AND e.release_id = rel.id
    ORDER BY e.executed_at DESC NULLS LAST, e.external_id DESC   -- an undated run never beats a dated one
    LIMIT 1
) latest ON true
WHERE latest.outcome IS DISTINCT FROM 'PASS'
ORDER BY rule, tests.priority, tests.requirement, tests.test;
