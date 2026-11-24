-- The coverage path for one requirement: requirement -> AC -> trace link -> test.
-- One row per (AC, test) pair. Nothing is filtered out here: statuses are shown
-- so the gap rules (later queries) can decide what counts. LEFT JOINs keep an AC
-- that has no test, with NULL in the test columns.

SELECT r.external_id AS requirement,
       a.external_id AS ac,
       a.status      AS ac_status,
       l.external_id AS link,
       l.status      AS link_status,
       t.external_id AS test,
       t.status      AS test_status
FROM requirement r
JOIN project p              ON p.id = r.project_id AND p.key = :project
LEFT JOIN acceptance_criterion a ON a.requirement_id = r.id
LEFT JOIN trace_link l      ON l.acceptance_criterion_id = a.id
LEFT JOIN test_case t       ON t.id = l.test_case_id
WHERE r.external_id = :requirement

UNION ALL

-- Links that go straight from requirement to test with no AC.
-- None in the reference data; Set A and Set C have no ACs (ADR 0002).
SELECT r.external_id, NULL, NULL, l.external_id, l.status, t.external_id, t.status
FROM requirement r
JOIN project p    ON p.id = r.project_id AND p.key = :project
JOIN trace_link l ON l.requirement_id = r.id AND l.acceptance_criterion_id IS NULL
JOIN test_case t  ON t.id = l.test_case_id
WHERE r.external_id = :requirement

ORDER BY ac NULLS LAST, test;
