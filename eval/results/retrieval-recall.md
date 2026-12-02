# Retrieval recall@k (W4-03)

Document-level recall over 10 golden scenarios, current documents only.

| Method | recall@3 | recall@5 |
|---|---|---|
| keyword | 0.82 | 0.82 |
| vector | 0.82 | 0.95 |
| hybrid | 0.78 | 0.95 |

## Per scenario (recall@5)

| Scenario | Expected | keyword | vector | hybrid |
|---|---|---|---|---|
| G-003 | DOC-01, DOC-02 | 1.00 | 1.00 | 1.00 |
| G-004 | DOC-01, DOC-04, DOC-07 | 1.00 | 1.00 | 1.00 |
| G-005 | DOC-02 | 1.00 | 1.00 | 1.00 |
| G-006 | DOC-06 | 0.00 (missed DOC-06) | 1.00 | 1.00 |
| G-007 | DOC-05 | 1.00 | 1.00 | 1.00 |
| G-008 | DOC-05 | 1.00 | 1.00 | 1.00 |
| G-009 | DOC-03 | 1.00 | 1.00 | 1.00 |
| G-027 | DOC-01, DOC-02, DOC-05, DOC-06 | 0.25 (missed DOC-02, DOC-05, DOC-06) | 0.50 (missed DOC-05, DOC-06) | 0.50 (missed DOC-02, DOC-05) |
| G-028 | DOC-05, DOC-07 | 1.00 | 1.00 | 1.00 |
| G-029 | DOC-05 | 1.00 | 1.00 | 1.00 |
