-- Evidence for one requirement: one row per linked test, with its runs and defects.
-- Like requirement_chain, nothing is judged here (no "open defect" or "passing" rule);
-- statuses are shown so the readiness rules (W2-04) can decide what counts.
WITH tests AS (
    -- trace_link.requirement_id is always set, so this finds tests linked through
    -- an AC and tests linked straight to the requirement.
    SELECT DISTINCT r.external_id AS requirement, t.id, t.external_id AS test, t.status AS test_status
    FROM requirement r
    JOIN project p ON p.id = r.project_id AND p.key = :project
    JOIN trace_link l ON l.requirement_id = r.id
    JOIN test_case t ON t.id = l.test_case_id
    WHERE r.external_id = :requirement
)
SELECT tests.requirement, tests.test, tests.test_status,
       runs.run_count, latest.outcome AS latest_outcome,
       latest.release AS latest_release, latest.executed_at AS latest_run_at,
       latest.run AS latest_run, latest.environment AS latest_environment,
       latest.build_id AS latest_build, latest.evidence_uri AS latest_evidence,
       defects.defects
FROM tests
-- How many times the test ran, in any release.
CROSS JOIN LATERAL (
    SELECT count(*) AS run_count FROM test_execution e WHERE e.test_case_id = tests.id
) runs
-- The most recent run. LEFT JOIN LATERAL ... ON true keeps a test that never ran.
LEFT JOIN LATERAL (
    SELECT e.outcome, rel.external_id AS release, e.executed_at,
           e.external_id AS run, e.environment, e.build_id, e.evidence_uri
    FROM test_execution e JOIN release rel ON rel.id = e.release_id
    WHERE e.test_case_id = tests.id
    ORDER BY e.executed_at DESC NULLS LAST, e.external_id DESC
    LIMIT 1
) latest ON true
-- Every defect raised against the test, as "DEF-0001 S1 OPEN", most severe first.
CROSS JOIN LATERAL (
    SELECT string_agg(d.external_id || ' ' || d.severity || ' ' || d.status, ', '
                      ORDER BY d.severity, d.external_id) AS defects
    FROM defect d WHERE d.test_case_id = tests.id
) defects
ORDER BY tests.test;
