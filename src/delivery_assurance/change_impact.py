"""Change impact and stale tests (W6-01): what a requirement change reaches, and what to do.

requirement_changes.csv is the source of truth (D1). The traversal and its rules are
hand-written SQL in sql/impact/ (ADR 0001); Python here only runs the queries and shapes
the rows. No LLM: every answer here is a query.
"""

from sqlalchemy import Connection, text

from delivery_assurance import retrieval
from delivery_assurance.traceability import run_sql

# Doc 07's section for each change type that has one (D2). Used to label a citation
# type-specific and checked by a test, so a retrieval change that breaks citations shows.
DOC07_SECTION = {"API_CHANGE": "2", "RULE_CHANGE": "3", "NFR_CHANGE": "4"}
# Security and scope changes have no section of their own: they cite the general guidance.
DOC07_GENERAL = ["DOC-07§1", "DOC-07§5"]
TYPE_WORDS = {"API_CHANGE": "API contract change", "RULE_CHANGE": "Business rule change",
              "NFR_CHANGE": "Non-functional change", "SECURITY_CHANGE": "Security change",
              "SCOPE_CHANGE": "Scope change"}


def impacted_items(conn: Connection, change_ids: list[str] | None = None,
                   what_if: tuple[str, str] | None = None,
                   project: str = "REFERENCE") -> list[dict]:
    """One row per (change, impacted item). what_if=(change_type, domain) analyses a
    hypothetical change on every requirement in that domain instead of the table (D8)."""
    wi_type, wi_domain = what_if or (None, None)
    return run_sql(conn, "impact/impacted_items", project=project, change_ids=change_ids,
                   what_if_type=wi_type, what_if_domain=wi_domain)


def doc07_conflicts(conn: Connection, project: str = "REFERENCE") -> list[dict]:
    """Doc 07's impact table row by row against the CSV; agrees=False is a data conflict (D1)."""
    return run_sql(conn, "impact/doc07_conflicts", project=project)


def stale_tests(conn: Connection, release: str | None = None,
                project: str = "REFERENCE") -> list[dict]:
    """Tests whose last PASS predates their requirement's version or an agreed change (D4)."""
    return run_sql(conn, "impact/stale_tests", project=project, release=release)


def doc07_citations(conn: Connection, change_type: str, description: str | None) -> list[dict]:
    """The Doc 07 section(s) a change cites, found through retrieval (D2).

    Searches Doc 07's prose only: its impact table (DOC-07-T1) names changes that disagree
    with the CSV (D1), so citing it would cite the wrong change. Each citation is
    {chunk_id, citation, type_specific}. Security and scope changes have no section of
    their own and cite the general guidance (§1, §5), labelled as such."""
    if change_type not in DOC07_SECTION:
        rows = conn.execute(text("""
            SELECT chunk_id, document_id, section, page_start FROM doc_chunk
            WHERE chunk_id = ANY(:ids) ORDER BY chunk_id"""), {"ids": DOC07_GENERAL})
        return [{"chunk_id": r.chunk_id, "type_specific": False,
                 "citation": f"{r.document_id} §{r.section} p.{r.page_start} "
                             f"[{r.chunk_id}, general: no section for {change_type}]"}
                for r in rows]
    query = f"{TYPE_WORDS[change_type]}: {description or ''}"
    hit = retrieval.search(conn, query, k=1, document_id="DOC-07", kind="prose")[0]
    return [{"chunk_id": hit.chunk_id, "citation": hit.citation,
             "type_specific": hit.section == DOC07_SECTION[change_type]}]
