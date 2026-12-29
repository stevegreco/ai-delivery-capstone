-- Readiness rule: an approved criterion has no active test (W8-27, ADR 0015 D3).
-- Coverage counts one active test per requirement, however many criteria it has. This looks at
-- each criterion. Run only for the projects in readiness.CRITERIA_RULE, DEMO for now.
-- CRITERION_NOT_TESTED -> REVIEW_REQUIRED, not BLOCKED: Doc 05 §2 speaks of requirements (B3).
-- Scope: APPROVED criteria of in-scope P0/P1 requirements. SUPERSEDED and DRAFT ones need no test.
SELECT 'CRITERION_NOT_TESTED' AS rule, 'REVIEW_REQUIRED' AS impact,
       r.external_id AS requirement, r.priority, a.external_id AS item,
       'Approved criterion ' || a.external_id || ' has no active test' AS detail,
       ARRAY[a.external_id, r.external_id] AS evidence
FROM release rel
JOIN project p ON p.id = rel.project_id AND p.key = :project
JOIN release_scope rs ON rs.release_id = rel.id AND rs.in_scope
JOIN requirement r ON r.id = rs.requirement_id AND r.priority IN ('P0', 'P1')
JOIN acceptance_criterion a ON a.requirement_id = r.id AND a.status = 'APPROVED'
WHERE rel.external_id = :release
  AND NOT EXISTS (SELECT 1 FROM trace_link l JOIN test_case t ON t.id = l.test_case_id
                  WHERE l.acceptance_criterion_id = a.id AND l.status = 'ACTIVE' AND t.status = 'ACTIVE')
ORDER BY r.priority, r.external_id, a.external_id;
