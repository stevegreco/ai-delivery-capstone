-- Readiness rules: open defects on requirements in the release's scope (W2-04).
-- Doc 05 §4: open S1 is release blocking; open S2 normally blocks unless a documented
-- risk acceptance exists. Acceptances are applied after the rules run (readiness.py, W6-02).
--   R3: "open" means OPEN or IN_PROGRESS.
--   R4: a defect belongs to the release if its requirement is in scope there,
--       whichever release it was logged in.
-- S3/S4 are reported as INFO: listed, but they don't change the decision. Closed and fixed
-- defects of any severity are ignored (W6-02 D1: Doc 05 §4 wins over goldens G-022 to G-026).
-- item: the defect, the key a risk acceptance names (W6-02 D2).
SELECT CASE d.severity WHEN 'S1' THEN 'OPEN_S1_DEFECT'
                       WHEN 'S2' THEN 'OPEN_S2_DEFECT'
                       ELSE 'OPEN_MINOR_DEFECT' END AS rule,
       CASE WHEN d.severity IN ('S1', 'S2') THEN 'BLOCKED' ELSE 'INFO' END AS impact,
       r.external_id AS requirement, r.priority, d.external_id AS item,
       d.severity || ' defect ' || d.status || ': ' || d.summary AS detail,
       array_remove(ARRAY[d.external_id, t.external_id, logged.external_id], NULL) AS evidence
FROM release rel
JOIN project p ON p.id = rel.project_id AND p.key = :project
JOIN release_scope rs ON rs.release_id = rel.id AND rs.in_scope
JOIN requirement r ON r.id = rs.requirement_id
JOIN defect d ON d.requirement_id = r.id AND d.status IN ('OPEN', 'IN_PROGRESS')
JOIN release logged ON logged.id = d.release_id   -- shown so R4's cross-release cases are visible
LEFT JOIN test_case t ON t.id = d.test_case_id
WHERE rel.external_id = :release
ORDER BY d.severity, d.external_id;
