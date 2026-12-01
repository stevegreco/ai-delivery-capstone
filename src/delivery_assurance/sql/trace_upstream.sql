-- Reverse lookup: from a test (TC-…) or a defect (DEF-…) up to the requirement(s) it
-- serves, and the releases those requirements are in. Answers "if this test fails,
-- or this defect stays open, what is affected?"
WITH start AS (
    SELECT t.id AS test_id, NULL::bigint AS defect_requirement_id, NULL::text AS defect
    FROM test_case t JOIN project p ON p.id = t.project_id AND p.key = :project
    WHERE t.external_id = :item
    UNION ALL
    -- A defect starts from its test. Its own requirement_id is kept for defects
    -- raised with no test (none in the reference data).
    SELECT d.test_case_id, d.requirement_id, d.external_id
    FROM defect d JOIN project p ON p.id = d.project_id AND p.key = :project
    WHERE d.external_id = :item
)
SELECT s.defect, t.external_id AS test, t.status AS test_status,
       l.external_id AS link, l.status AS link_status,
       a.external_id AS ac, a.status AS ac_status,
       r.external_id AS requirement, r.priority,
       (SELECT string_agg(rel.external_id, ', ' ORDER BY rel.external_id)
        FROM release_scope rs JOIN release rel ON rel.id = rs.release_id
        WHERE rs.requirement_id = r.id AND rs.in_scope) AS releases
FROM start s
LEFT JOIN test_case t ON t.id = s.test_id
-- Only links reach a requirement. A test with no link comes back with no requirement:
-- that is the orphan signal (piece 6), not something to paper over with test.requirement_id.
LEFT JOIN trace_link l ON l.test_case_id = t.id
LEFT JOIN acceptance_criterion a ON a.id = l.acceptance_criterion_id
LEFT JOIN requirement r ON r.id = COALESCE(l.requirement_id, s.defect_requirement_id)
ORDER BY requirement, ac;
