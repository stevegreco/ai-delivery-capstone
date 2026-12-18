-- Readiness rules: in-scope requirements with no active test (W2-04, split in W6-02).
-- Covered uses the W2-03 definition (D1): at least one ACTIVE test on an ACTIVE link.
--   UNCOVERED_P0                P0 with no active test -> BLOCKED. A documented risk acceptance
--                               can turn it into ACCEPTED_RISK (Doc 05 T1: "blocks release unless
--                               formally waived"; W6-02 D3).
--   UNCOVERED_RELEASE_BLOCKING  release-blocking P1 (or lower), no active test -> BLOCKED.
--                               Never acceptable: Doc 05 §2 gives every release-blocking
--                               requirement an active verification path and names no waiver.
--   UNCOVERED_P1                other P1, no active test -> REVIEW_REQUIRED (§4: "explicit review")
-- A P0 that is also release-blocking is UNCOVERED_P0: T1's waiver is written for P0.
-- Evidence: the requirement plus any linked tests that aren't ACTIVE, so the reader
-- can tell "no test written" from "tests still in review".
-- item: what the reason is about, the key a risk acceptance names (here the requirement).
WITH scoped AS (
    SELECT r.id, r.external_id, r.priority, rs.release_blocking
    FROM release rel
    JOIN project p ON p.id = rel.project_id AND p.key = :project
    JOIN release_scope rs ON rs.release_id = rel.id AND rs.in_scope
    JOIN requirement r ON r.id = rs.requirement_id
    WHERE rel.external_id = :release
)
SELECT CASE WHEN s.priority = 'P0' THEN 'UNCOVERED_P0'
            WHEN s.release_blocking THEN 'UNCOVERED_RELEASE_BLOCKING'
            ELSE 'UNCOVERED_P1' END AS rule,
       CASE WHEN s.release_blocking OR s.priority = 'P0' THEN 'BLOCKED'
            ELSE 'REVIEW_REQUIRED' END AS impact,
       s.external_id AS requirement, s.priority, s.external_id AS item,
       CASE WHEN s.release_blocking THEN 'Release-blocking ' ELSE '' END
           || s.priority || ' requirement has no active test ('
           || count(t.id) || ' linked, none ACTIVE)' AS detail,
       ARRAY[s.external_id] || array_remove(array_agg(t.external_id ORDER BY t.external_id), NULL)
           AS evidence  -- the requirement itself first, so the list is never empty
FROM scoped s
LEFT JOIN trace_link l ON l.requirement_id = s.id
LEFT JOIN test_case t ON t.id = l.test_case_id
WHERE s.release_blocking OR s.priority IN ('P0', 'P1')
GROUP BY s.id, s.external_id, s.priority, s.release_blocking
HAVING count(*) FILTER (WHERE t.status = 'ACTIVE' AND l.status = 'ACTIVE') = 0
ORDER BY rule, s.priority, s.external_id;
