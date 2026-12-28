-- The tests the agent may consider for one requirement (W8-04): one row per test on an ACTIVE
-- link, with its status columns (mock_runner.why_not_eligible decides, D4) and the builds it was
-- recorded on in one environment, newest first. Outcomes are left out on purpose.
--
-- Params: :project, :requirement, :environment
SELECT r.title AS requirement_title, r.priority,
       t.external_id AS test, t.title, t.test_type, t.status, t.automation_status,
       ARRAY(SELECT e.build_id FROM test_execution e
             WHERE e.test_case_id = t.id AND e.environment = :environment AND e.build_id IS NOT NULL
             GROUP BY e.build_id
             ORDER BY max(e.executed_at) DESC, e.build_id DESC) AS builds
FROM requirement r
JOIN project p   ON p.id = r.project_id AND p.key = :project
JOIN test_case t ON t.id IN (SELECT l.test_case_id FROM trace_link l
                             WHERE l.requirement_id = r.id AND l.status = 'ACTIVE')
WHERE r.external_id = :requirement
ORDER BY t.external_id;
