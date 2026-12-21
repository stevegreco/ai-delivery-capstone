-- Readiness rule: the release has no requirement in scope (W7-03 D7).
-- Every other rule looks at in-scope requirements, so without this one a release with none
-- returned no reasons and came out READY with nothing checked. Set C's Train-8 is the case:
-- a change and a feature name it, but no scope file covers it.
-- NO_SCOPE -> REVIEW_REQUIRED: a person has to supply the scope. It isn't BLOCKED because
-- nothing is known to be wrong. It names no requirement, so those columns are NULL.
SELECT 'NO_SCOPE' AS rule, 'REVIEW_REQUIRED' AS impact,
       CAST(NULL AS text) AS requirement, CAST(NULL AS text) AS priority,
       rel.external_id AS item,
       'No requirement is in scope for ' || rel.external_id || ', so nothing was checked' AS detail,
       ARRAY[rel.external_id] AS evidence
FROM release rel
JOIN project p ON p.id = rel.project_id AND p.key = :project
WHERE rel.external_id = :release
  AND NOT EXISTS (SELECT 1 FROM release_scope rs WHERE rs.release_id = rel.id AND rs.in_scope);
