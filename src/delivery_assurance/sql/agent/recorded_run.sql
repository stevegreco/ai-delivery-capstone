-- The recorded run a mock run replays (W8-04, D2): same test, environment and build. The newest
-- one when the test ran twice on that build (one case in the reference data); an undated run comes
-- last. No row = no evidence.
--
-- Params: :project, :test, :environment, :build
SELECT e.external_id AS replay_of, e.outcome, e.executed_at AS recorded_at,
       e.duration_seconds, e.evidence_uri
FROM test_execution e
JOIN test_case t ON t.id = e.test_case_id
JOIN project p   ON p.id = t.project_id AND p.key = :project
WHERE t.external_id = :test AND e.environment = :environment AND e.build_id = :build
ORDER BY e.executed_at DESC NULLS LAST, e.external_id DESC
LIMIT 1;
