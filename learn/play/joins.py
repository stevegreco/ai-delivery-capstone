"""Tables-and-joins playground: follow one requirement down its chain, and see
what each kind of join keeps, drops or multiplies.

    uv run python learn/play/joins.py                  # the three join demos
    uv run python learn/play/joins.py --req REQ-005    # one requirement's chain (project query)

--req runs the project's own requirement_chain.sql. The demos are short
read-only queries over the same tables; nothing is written.
"""

import argparse

from sqlalchemy import text

from delivery_assurance.db import get_engine
from delivery_assurance.traceability import requirement_chain

DEMOS = [
    ("INNER JOIN keeps only ACs that have a trace link",
     """SELECT count(DISTINCT a.id) FROM acceptance_criterion a
        JOIN trace_link l ON l.acceptance_criterion_id = a.id"""),
    ("LEFT JOIN keeps every AC, with NULLs where there's no link",
     """SELECT count(DISTINCT a.id) FROM acceptance_criterion a
        LEFT JOIN trace_link l ON l.acceptance_criterion_id = a.id"""),
    ("…so the ACs with no link at all are the ones only LEFT JOIN can show",
     """SELECT count(*) FROM acceptance_criterion a
        LEFT JOIN trace_link l ON l.acceptance_criterion_id = a.id WHERE l.id IS NULL"""),
    ("Joining REQ-005 down to its test runs: rows returned",
     """SELECT count(*) FROM requirement r
        JOIN acceptance_criterion a ON a.requirement_id = r.id
        JOIN trace_link l ON l.acceptance_criterion_id = a.id
        JOIN test_case t ON t.id = l.test_case_id
        JOIN test_execution e ON e.test_case_id = t.id
        WHERE r.external_id = 'REQ-005'"""),
    ("…the same join, counting distinct tests instead of rows",
     """SELECT count(DISTINCT t.id) FROM requirement r
        JOIN acceptance_criterion a ON a.requirement_id = r.id
        JOIN trace_link l ON l.acceptance_criterion_id = a.id
        JOIN test_case t ON t.id = l.test_case_id
        JOIN test_execution e ON e.test_case_id = t.id
        WHERE r.external_id = 'REQ-005'"""),
    ("Search chunks per document status, via a JOIN to the registry (one source of truth)",
     """SELECT string_agg(status || ': ' || n, ', ' ORDER BY status) FROM (
          SELECT d.status, count(*) AS n FROM doc_chunk c
          JOIN source_document d ON d.external_id = c.document_id GROUP BY d.status) s"""),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--req", help="e.g. REQ-005: show its requirement -> AC -> link -> test chain")
    a = ap.parse_args()
    with get_engine().connect() as conn:
        if a.req:
            rows = requirement_chain(conn, a.req)
            print(f"\n{a.req}: one row per (AC, test) pair; '-' means the LEFT JOIN found nothing\n")
            print(f"  {'AC':<9} {'AC status':<10} {'link':<9} {'link status':<12} {'test':<8} test status")
            for r in rows:
                print(f"  {r['ac'] or '-':<9} {r['ac_status'] or '-':<10} {r['link'] or '-':<9}"
                      f" {r['link_status'] or '-':<12} {r['test'] or '-':<8} {r['test_status'] or '-'}")
            print()
            return
        print()
        for label, sql in DEMOS:
            print(f"  {conn.execute(text(sql)).scalar_one()!s:>24}   {label}")
        print()


if __name__ == "__main__":
    main()
