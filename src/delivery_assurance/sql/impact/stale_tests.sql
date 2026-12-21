-- Stale tests (W6-01, D4): a historical PASS is not current coverage (use case §15).
-- Three signals, reported as separate reasons (a test can have more than one):
--   STALE_VERSION  the test's last PASS is older than its requirement's effective_date,
--                  i.e. it passed against an earlier version of the requirement.
--   STALE_CHANGE   the test's last PASS is older than the latest APPROVED or IMPLEMENTING
--                  change on its requirement. Catches changes not yet turned into a new
--                  version. PROPOSED changes never make a test stale (D3).
--   STALE_UNDATED  the test's last PASS, or the latest APPROVED or IMPLEMENTING change on its
--                  requirement, has no date (W7-03 D6). Which came first is unknown, so the
--                  PASS can't be shown to be current and a person has to decide.
-- The data keeps only each requirement's current version, so both signals are dates.
-- A PASS on the same day counts as current (dates, not times, are compared).
-- A PASS from any release counts; the release is in the evidence (D4).
-- A test with no PASS at all isn't stale: it has no passing evidence to doubt.
--   The readiness rules already report it (LATEST_RUN_*).
-- A test belongs to every requirement it is owned by or trace-linked to.
--
-- Params: :project, :release (NULL = every requirement; else those in scope for it)
WITH proj AS (
    SELECT id FROM project WHERE key = :project
),
pairs AS (
    SELECT DISTINCT r.id AS req_id, r.external_id AS requirement, r.version, r.effective_date,
           t.id AS test_id, t.external_id AS test
    FROM requirement r
    JOIN proj ON proj.id = r.project_id
    JOIN test_case t ON t.requirement_id = r.id
                     OR t.id IN (SELECT l.test_case_id FROM trace_link l WHERE l.requirement_id = r.id)
    WHERE CAST(:release AS text) IS NULL
       OR r.id IN (SELECT rs.requirement_id FROM release_scope rs
                   JOIN release rel ON rel.id = rs.release_id
                   WHERE rs.in_scope AND rel.external_id = CAST(:release AS text))
),
last_pass AS (
    SELECT DISTINCT ON (e.test_case_id) e.test_case_id, e.external_id AS run,
           e.executed_at::date AS passed_on, rel.external_id AS run_release
    FROM test_execution e JOIN release rel ON rel.id = e.release_id
    WHERE e.outcome = 'PASS'
    ORDER BY e.test_case_id, e.executed_at DESC NULLS LAST, e.external_id DESC
),
latest_change AS (
    SELECT DISTINCT ON (c.requirement_id) c.requirement_id, c.external_id AS change_id,
           c.change_type, c.status, c.requested_date
    FROM requirement_change c JOIN proj ON proj.id = c.project_id
    WHERE c.status IN ('APPROVED', 'IMPLEMENTING')
    ORDER BY c.requirement_id, c.requested_date DESC, c.external_id DESC
)
SELECT 'STALE_VERSION' AS rule, p.test, p.requirement,
       'Last PASS ' || lp.run || ' on ' || lp.passed_on || ' (' || lp.run_release
           || ') predates ' || p.requirement || ' v' || p.version
           || ', effective ' || p.effective_date AS detail,
       lp.passed_on AS last_pass, p.effective_date AS since,
       ARRAY[p.test, lp.run, p.requirement] AS evidence
FROM pairs p JOIN last_pass lp ON lp.test_case_id = p.test_id
WHERE lp.passed_on < p.effective_date
UNION ALL
SELECT 'STALE_CHANGE', p.test, p.requirement,
       'Last PASS ' || lp.run || ' on ' || lp.passed_on || ' (' || lp.run_release
           || ') predates ' || lc.change_id || ' (' || lc.change_type || ', ' || lc.status
           || ', requested ' || lc.requested_date || ')',
       lp.passed_on, lc.requested_date,
       ARRAY[p.test, lp.run, p.requirement, lc.change_id]
FROM pairs p
JOIN last_pass lp ON lp.test_case_id = p.test_id
JOIN latest_change lc ON lc.requirement_id = p.req_id
WHERE lp.passed_on < lc.requested_date
UNION ALL
SELECT 'STALE_UNDATED', p.test, p.requirement,
       'Last PASS ' || lp.run || ' (' || coalesce(lp.passed_on::text, 'undated') || ', ' || lp.run_release
           || ') can''t be shown to follow ' || lc.change_id || ' (' || lc.change_type || ', ' || lc.status
           || ', ' || coalesce('requested ' || lc.requested_date, 'undated') || ')',
       lp.passed_on, lc.requested_date,
       ARRAY[p.test, lp.run, p.requirement, lc.change_id]
FROM pairs p
JOIN last_pass lp ON lp.test_case_id = p.test_id
JOIN latest_change lc ON lc.requirement_id = p.req_id
WHERE lp.passed_on IS NULL OR lc.requested_date IS NULL
ORDER BY rule, test, requirement;
