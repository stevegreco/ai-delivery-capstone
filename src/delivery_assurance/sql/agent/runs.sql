-- Agent runs for a page (W8-15): one run, or the latest ones with those waiting for a person first.
-- Two states are worked out here, because nothing is running to write them down: a waiting run
-- past its time is EXPIRED, and a RUNNING run whose process no longer holds its lock was
-- INTERRUPTED (agent.working). live = that lock is held.
--
-- Params: :project, :run_id (NULL = all), :limit, :run_lock
WITH run AS (
    SELECT r.*, q.title, p.version, p.expires_at,
           CASE WHEN r.state = 'WAITING_FOR_APPROVAL' AND p.expires_at <= clock_timestamp() THEN 'EXPIRED'
                WHEN r.state IS NULL OR (r.state = 'RUNNING' AND NOT EXISTS (
                    SELECT 1 FROM pg_locks k
                    WHERE k.locktype = 'advisory' AND k.granted AND k.objsubid = 2
                      AND k.database = (SELECT oid FROM pg_database WHERE datname = current_database())
                      AND k.classid = CAST(CAST(:run_lock AS bigint) AS oid)
                      AND k.objid = CAST(CAST(r.id AS bigint) AS oid))) THEN 'INTERRUPTED'
                ELSE r.state END AS state_now
    FROM agent_run r
    LEFT JOIN agent_pause p ON p.agent_run_id = r.id
    LEFT JOIN project j     ON j.key = r.project
    LEFT JOIN requirement q ON q.project_id = j.id AND q.external_id = r.requirement
    WHERE r.project = :project AND (CAST(:run_id AS int) IS NULL OR r.id = :run_id)
), latest AS (
    SELECT * FROM run ORDER BY state_now = 'WAITING_FOR_APPROVAL' DESC, id DESC LIMIT :limit
)
SELECT l.*, c.cost_usd
FROM latest l
CROSS JOIN LATERAL (
    -- From the call log, so an interrupted run's calls count too. NULL: a call had no known price.
    SELECT CASE WHEN bool_or(m.cost_usd IS NULL) THEN NULL ELSE COALESCE(sum(m.cost_usd), 0) END AS cost_usd
    FROM llm_call m WHERE m.trace_id = l.trace_id AND m.prompt_version = l.prompt_version) c
ORDER BY l.state_now = 'WAITING_FOR_APPROVAL' DESC, l.id DESC;
