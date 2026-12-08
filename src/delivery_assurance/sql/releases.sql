-- Every release of a project, with how many requirements it has in scope.
-- Used by the reviewer view's home page (W8-01) to list releases.
SELECT rel.external_id AS release,
       count(*) FILTER (WHERE rs.in_scope)                          AS in_scope,
       count(*) FILTER (WHERE rs.in_scope AND rs.release_blocking) AS release_blocking
FROM release rel
JOIN project p ON p.id = rel.project_id AND p.key = :project
LEFT JOIN release_scope rs ON rs.release_id = rel.id
GROUP BY rel.external_id
ORDER BY rel.external_id;
