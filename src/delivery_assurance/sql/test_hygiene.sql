-- Test hygiene problems (decision D5, W2-03). One row per problem test.
--   ORPHAN             a test with no ACTIVE trace link: it runs, but proves nothing
--                      about any requirement.
--   NOT_ACTIVE_LINKED  a test that isn't ACTIVE (e.g. NEEDS_REVIEW) but still has an
--                      ACTIVE link: the link suggests coverage the test can't give.
SELECT t.external_id AS test, t.status AS test_status, t.title,
       count(l.id) FILTER (WHERE l.status = 'ACTIVE') AS active_links,
       string_agg(DISTINCT r.external_id, ', ') AS requirements,
       CASE WHEN count(l.id) FILTER (WHERE l.status = 'ACTIVE') = 0 THEN 'ORPHAN'
            ELSE 'NOT_ACTIVE_LINKED' END AS issue
FROM test_case t
JOIN project p ON p.id = t.project_id AND p.key = :project
LEFT JOIN trace_link l ON l.test_case_id = t.id
LEFT JOIN requirement r ON r.id = l.requirement_id AND l.status = 'ACTIVE'
GROUP BY t.id, t.external_id, t.status, t.title
HAVING count(l.id) FILTER (WHERE l.status = 'ACTIVE') = 0
    OR t.status NOT IN ('ACTIVE', 'RETIRED')   -- a person retired it on purpose (W8-27)
ORDER BY issue, test;
