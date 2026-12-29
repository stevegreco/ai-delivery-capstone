-- Change impact (W6-01): every item a requirement change reaches, one row per (change, item).
-- requirement_changes.csv is the source of truth (D1). Use case §3.5 and §14.
--
-- Params:
--   :project
--   :change_ids     text[] of change IDs, or NULL for every change in the project
--   :what_if_type   a change type, or NULL. When set, the table is ignored and one
--   :what_if_domain   hypothetical change WHAT-IF hits every requirement in this domain (D8)
--
-- scope:
--   DIRECT    reached through the requirement: its stories, ACs, tests (owned or linked
--             by a trace link), those tests' runs, and defects on the requirement or its tests.
--   POSSIBLE  widened by domain, only where Doc 07 asks for it (D6):
--             API_CHANGE       the domain's endpoints + other same-domain requirements' tests (§2)
--             SECURITY_CHANGE  the domain's endpoints (they carry the auth settings)
--             Endpoints have no requirement link in the data; domain is the only join.
WITH proj AS (
    SELECT id FROM project WHERE key = :project
),
chg AS (
    SELECT c.external_id AS change_id, c.change_type, c.status AS change_status,
           rel.external_id AS target_release, c.requested_date,
           c.requirement_id, CAST(NULL AS text) AS domain
    FROM requirement_change c
    JOIN proj ON proj.id = c.project_id
    JOIN release rel ON rel.id = c.target_release_id
    WHERE CAST(:what_if_type AS text) IS NULL
      AND (CAST(:change_ids AS text[]) IS NULL
           OR c.external_id = ANY(CAST(:change_ids AS text[])))
    UNION ALL
    SELECT 'WHAT-IF', CAST(:what_if_type AS text), 'WHAT_IF', NULL, NULL,
           NULL, CAST(:what_if_domain AS text)
    WHERE CAST(:what_if_type AS text) IS NOT NULL
),
-- The changed requirement(s). LEFT JOIN: a change with no requirement is never dropped.
req AS (
    SELECT chg.*, r.id AS req_id, r.external_id AS requirement, r.domain AS req_domain,
           r.version, r.effective_date
    FROM chg
    LEFT JOIN requirement r
      ON r.project_id = (SELECT id FROM proj)
     AND (r.id = chg.requirement_id OR (chg.requirement_id IS NULL AND r.domain = chg.domain))
),
-- Direct tests: owned by the requirement, or linked to it by a trace link.
direct_tests AS (
    SELECT DISTINCT req.change_id, req.req_id, req.requirement, t.id AS test_id,
           t.external_id AS test, t.status, t.test_type
    FROM req
    JOIN (SELECT requirement_id, id AS test_id FROM test_case   -- UNION, not OR: see stale_tests.sql
          UNION
          SELECT requirement_id, test_case_id FROM trace_link) o ON o.requirement_id = req.req_id
    JOIN test_case t ON t.id = o.test_id
),
items AS (
    SELECT req.change_id, req.requirement, 'REQUIREMENT' AS item_type,
           req.requirement AS item_id,
           CASE WHEN req.req_id IS NULL THEN 'MISSING' ELSE 'v' || req.version END AS item_status,
           'DIRECT' AS scope,
           CASE WHEN req.req_id IS NULL THEN 'change names no requirement in the data'
                ELSE 'effective ' || req.effective_date END AS detail
    FROM req
    UNION ALL
    SELECT req.change_id, req.requirement, 'STORY', s.external_id, s.status, 'DIRECT', NULL
    FROM req JOIN user_story s ON s.requirement_id = req.req_id
    UNION ALL
    SELECT req.change_id, req.requirement, 'AC', a.external_id, a.status, 'DIRECT', a.criterion_type
    FROM req JOIN acceptance_criterion a ON a.requirement_id = req.req_id
    UNION ALL
    SELECT dt.change_id, dt.requirement, 'TEST', dt.test, dt.status, 'DIRECT', dt.test_type
    FROM direct_tests dt
    UNION ALL
    SELECT dt.change_id, dt.requirement, 'RUN', e.external_id, e.outcome, 'DIRECT',
           dt.test || ' in ' || rel.external_id || ' at ' || coalesce(to_char(e.executed_at, 'YYYY-MM-DD HH24:MI'), 'an unknown date')
    FROM direct_tests dt
    JOIN test_execution e ON e.test_case_id = dt.test_id
    JOIN release rel ON rel.id = e.release_id
    UNION ALL
    SELECT req.change_id, req.requirement, 'DEFECT', d.external_id, d.status, 'DIRECT',
           d.severity || ': ' || d.summary
    FROM req JOIN defect d
      ON d.requirement_id = req.req_id
      OR d.test_case_id IN (SELECT dt.test_id FROM direct_tests dt
                            WHERE dt.change_id = req.change_id AND dt.req_id = req.req_id)
    UNION ALL
    -- POSSIBLE: the domain's endpoints, for API and security changes.
    SELECT req.change_id, NULL, 'ENDPOINT', ep.external_id, ep.method || ' ' || ep.path,
           'POSSIBLE', 'same domain (' || ep.domain || '), auth ' || coalesce(ep.authentication, '?')
    FROM req JOIN api_endpoint ep
      ON ep.project_id = (SELECT id FROM proj) AND ep.domain = req.req_domain
    WHERE req.change_type IN ('API_CHANGE', 'SECURITY_CHANGE')
    UNION ALL
    -- POSSIBLE: other same-domain requirements' tests, for API changes (downstream flows).
    SELECT req.change_id, other.external_id, 'TEST', t.external_id, t.status, 'POSSIBLE',
           'same domain (' || other.domain || '), ' || coalesce(t.test_type, '?')
    FROM req
    JOIN requirement other ON other.project_id = (SELECT id FROM proj)
                          AND other.domain = req.req_domain AND other.id <> req.req_id
    JOIN test_case t ON t.requirement_id = other.id
    WHERE req.change_type = 'API_CHANGE'
      AND t.id NOT IN (SELECT dt.test_id FROM direct_tests dt WHERE dt.change_id = req.change_id)
),
-- The action table (D5): change type x item type -> action. Sources:
--   RULE      Doc 07 §3 (positive, negative, boundary, regression), use case §26 (new boundary cases)
--   API       Doc 07 §5 ("regenerate/repair affected tests")
--   NFR       Doc 07 §4 (the SLO is the test oracle: update it and rerun)
--   SECURITY  Doc 07 §5 ("add negative and authorization tests")
--   SCOPE     a new segment needs new ACs and tests; existing ones still hold for the old one
-- NEW_TEST_REQUIRED sits on the REQUIREMENT row: the requirement needs a test that doesn't exist yet.
action_table (change_type, item_type, action) AS (
    VALUES ('RULE_CHANGE',     'REQUIREMENT', 'NEW_TEST_REQUIRED'),
           ('RULE_CHANGE',     'AC',          'REGENERATE'),
           ('RULE_CHANGE',     'TEST',        'REGENERATE'),
           ('RULE_CHANGE',     'STORY',       'REVALIDATE'),
           ('API_CHANGE',      'REQUIREMENT', 'NO_ACTION'),
           ('API_CHANGE',      'AC',          'REGENERATE'),
           ('API_CHANGE',      'TEST',        'REGENERATE'),
           ('API_CHANGE',      'STORY',       'REVALIDATE'),
           ('NFR_CHANGE',      'REQUIREMENT', 'NO_ACTION'),
           ('NFR_CHANGE',      'AC',          'REVALIDATE'),
           ('NFR_CHANGE',      'TEST',        'REVALIDATE'),
           ('NFR_CHANGE',      'STORY',       'NO_ACTION'),
           ('SECURITY_CHANGE', 'REQUIREMENT', 'NEW_TEST_REQUIRED'),
           ('SECURITY_CHANGE', 'AC',          'REVALIDATE'),
           ('SECURITY_CHANGE', 'TEST',        'REVALIDATE'),
           ('SECURITY_CHANGE', 'STORY',       'REVALIDATE'),
           ('SCOPE_CHANGE',    'REQUIREMENT', 'NEW_TEST_REQUIRED'),
           ('SCOPE_CHANGE',    'AC',          'REGENERATE'),
           ('SCOPE_CHANGE',    'TEST',        'REVALIDATE'),
           ('SCOPE_CHANGE',    'STORY',       'REGENERATE')
)
SELECT DISTINCT chg.change_id, chg.change_type, chg.change_status, chg.target_release,
       chg.requested_date, items.requirement, items.item_type, items.item_id,
       items.item_status, items.scope, items.detail,
       CASE
           WHEN items.item_status = 'MISSING' THEN 'NO_ACTION'
           -- Runs have no action of their own: whether one is still evidence is the stale rule (D4).
           WHEN items.item_type = 'RUN' THEN 'NO_ACTION'
           -- Closed defects stay listed as evidence; open ones need reassessing (use case §3.5).
           WHEN items.item_type = 'DEFECT' THEN
               CASE WHEN items.item_status IN ('OPEN', 'IN_PROGRESS') THEN 'REVALIDATE'
                    ELSE 'NO_ACTION' END
           -- Widened items are only possibly affected: check them, don't rewrite them.
           WHEN items.scope = 'POSSIBLE' THEN 'REVALIDATE'
           ELSE a.action
       END AS action,
       -- D3: a PROPOSED change is a forecast. It shows what's coming but makes nothing stale.
       chg.change_status = 'PROPOSED' AS forecast
FROM items
JOIN chg ON chg.change_id = items.change_id
LEFT JOIN action_table a ON a.change_type = chg.change_type AND a.item_type = items.item_type
ORDER BY chg.change_id, items.scope, items.item_type, items.item_id, items.requirement;
