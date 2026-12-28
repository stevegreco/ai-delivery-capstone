-- The tests the agent may consider for one requirement (W8-04): one row per test on an ACTIVE
-- link, with its status columns (mock_runner.why_not_eligible decides, D4) and the builds it was
-- recorded on in one environment, newest run first, with the date of that run: build numbers don't
-- follow run order (TC-0021's highest build is its oldest run). Outcomes are left out on purpose.
-- No row = no such requirement; one row with a NULL test = the requirement has no linked test.
--
-- Params: :project, :requirement, :environment
SELECT r.title AS requirement_title, r.priority,
       t.external_id AS test, t.title, t.test_type, t.status, t.automation_status,
       COALESCE((SELECT jsonb_agg(jsonb_build_object('build_id', b.build_id, 'last_run', b.last_run::date)
                                  ORDER BY b.last_run DESC NULLS LAST, b.build_id DESC)
                 FROM (SELECT e.build_id, max(e.executed_at) AS last_run FROM test_execution e
                       WHERE e.test_case_id = t.id AND e.environment = :environment
                         AND e.build_id IS NOT NULL
                       GROUP BY e.build_id) b), '[]') AS builds
FROM requirement r
JOIN project p   ON p.id = r.project_id AND p.key = :project
LEFT JOIN test_case t ON t.id IN (SELECT l.test_case_id FROM trace_link l
                             WHERE l.requirement_id = r.id AND l.status = 'ACTIVE')
WHERE r.external_id = :requirement
ORDER BY t.external_id;
