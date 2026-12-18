-- The tests the readiness rules check, one row per (requirement, test) (W6-02 D4).
-- ACTIVE tests on ACTIVE links for in-scope P0/P1 requirements: the same scope as
-- latest_runs.sql (every release-blocking requirement in the data is P0 or P1).
-- Used to keep the stale-test rule to that scope; staleness itself is W6-01's query
-- (sql/impact/stale_tests.sql), so there is one definition of "stale".
SELECT DISTINCT r.external_id AS requirement, r.priority, t.external_id AS test
FROM release rel
JOIN project p ON p.id = rel.project_id AND p.key = :project
JOIN release_scope rs ON rs.release_id = rel.id AND rs.in_scope
JOIN requirement r ON r.id = rs.requirement_id AND r.priority IN ('P0', 'P1')
JOIN trace_link l ON l.requirement_id = r.id AND l.status = 'ACTIVE'
JOIN test_case t ON t.id = l.test_case_id AND t.status = 'ACTIVE'
WHERE rel.external_id = :release
ORDER BY r.priority, r.external_id, t.external_id;
