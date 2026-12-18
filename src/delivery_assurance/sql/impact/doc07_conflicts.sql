-- Doc 07's release impact table (DOC-07-T1) against requirement_changes.csv (W6-01, D1).
-- The CSV is the source of truth; a Doc 07 row that describes a different change is a
-- data conflict to report, not a reason to change the analysis.
--
-- doc07 is DOC-07-T1 as read, one row per change it names: what Doc 07 says the change
-- is, and the change type and domain that description implies. tests/test_change_impact.py
-- checks that every change ID here appears in the indexed DOC-07-T1 chunk.
--
-- Params: :project
WITH doc07 (change_id, doc07_says, doc07_type, doc07_domain) AS (
    VALUES ('CR-011', 'new mandatory checkout field (Checkout API, UI, tests)', 'API_CHANGE', 'checkout'),
           ('CR-019', 'stricter admin step-up (Identity/security)', 'SECURITY_CHANGE', 'identity'),
           ('CR-027', 'p95 target tightened (Platform NFR)', 'NFR_CHANGE', 'platform'),
           ('CR-034', 'refund rule change (Refunds, payment policy)', 'RULE_CHANGE', 'refunds')
)
SELECT doc07.change_id, doc07.doc07_says, doc07.doc07_type, doc07.doc07_domain,
       c.change_type AS csv_type, r.domain AS csv_domain, r.external_id AS csv_requirement,
       left(c.change_description, 80) AS csv_says,
       (c.change_type = doc07.doc07_type AND r.domain = doc07.doc07_domain) IS TRUE AS agrees,
       array_remove(ARRAY['DOC-07-T1', c.external_id, r.external_id], NULL) AS evidence
FROM doc07
LEFT JOIN (requirement_change c JOIN project p ON p.id = c.project_id AND p.key = :project)
       ON c.external_id = doc07.change_id
LEFT JOIN requirement r ON r.id = c.requirement_id
ORDER BY doc07.change_id;
