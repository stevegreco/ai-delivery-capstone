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


ACTION_ORDER = ["NEW_TEST_REQUIRED", "REGENERATE", "REVALIDATE", "NO_ACTION"]


def render(conn: Connection, change_ids: list[str] | None = None, release: str | None = None,
           what_if: tuple[str, str] | None = None, project: str = "REFERENCE") -> str:
    """The impact list and the stale-test list as Markdown. Formatting only: every row and
    action comes from the queries above."""
    from collections import Counter
    from itertools import groupby

    from delivery_assurance.report import table

    rows = impacted_items(conn, change_ids, what_if, project)
    if release:
        rows = [r for r in rows if r["target_release"] == release]
    stale = [] if what_if else stale_tests(conn, release, project)
    if change_ids:   # stale tests on the changed requirements only, not on widened ones
        changed = {r["item_id"] for r in rows if r["item_type"] == "REQUIREMENT"}
        stale = [s for s in stale if s["requirement"] in changed]
    scope = (f"what-if {what_if[0]} on {what_if[1]}" if what_if
             else ", ".join(change_ids) if change_ids else release or "all changes")
    changes = {r["change_id"]: r for r in rows}

    out = [f"# Change impact: {scope}", "",
           "Source of truth: requirement_changes.csv. Actions come from a fixed table per change type "
           "and item type (sql/impact/impacted_items.sql). PROPOSED changes are forecasts: they show "
           "what's coming and make nothing stale.", ""]
    statuses = Counter(c["change_status"] for c in changes.values())
    actions = Counter(r["action"] for r in rows if r["item_type"] != "RUN")
    out += [f"- **Changes:** {len(changes)} ("
            + ", ".join(f"{n} {s}" for s, n in sorted(statuses.items())) + ")",
            "- **Actions:** " + ", ".join(f"{actions[a]} {a}" for a in ACTION_ORDER if actions[a]),
            f"- **Stale tests:** {len({s['test'] for s in stale})} "
            f"({', '.join(f'{n} {k}' for k, n in sorted(Counter(s['rule'] for s in stale).items()))})"
            if stale else "- **Stale tests:** none", ""]

    if what_if:
        out += [f"No change in requirement_changes.csv is a {what_if[0]} on {what_if[1]}: this is a "
                "hypothetical change applied to every requirement in the domain.", ""]
    elif project == "REFERENCE":   # Doc 07's table names the reference project's changes only
        conflicts = doc07_conflicts(conn)
        out += ["## Doc 07 against the CSV", "",
                "Doc 07's impact table (DOC-07-T1) names four changes. The CSV wins; a row that "
                "describes a different change is a data conflict.", "",
                table([{**c, "agrees": "yes" if c["agrees"] else "CONFLICT",
                        "doc07": f"{c['doc07_type']} on {c['doc07_domain']}: {c['doc07_says']}",
                        "csv": f"{c['csv_type']} on {c['csv_domain']} ({c['csv_requirement']})",
                        "evidence": ", ".join(c["evidence"])} for c in conflicts],
                      ["change_id", "agrees", "doc07", "csv", "evidence"]), ""]

    out += ["## Impact list", ""]
    for change_id, group in groupby(rows, key=lambda r: r["change_id"]):
        group = list(group)
        c = group[0]
        cites = doc07_citations(conn, c["change_type"], _description(conn, change_id, what_if, project))
        reqs = sorted({r["item_id"] for r in group if r["item_type"] == "REQUIREMENT" and r["item_id"]})
        forecast = " · **forecast**" if c["forecast"] else ""
        out += [f"### {change_id} · {c['change_type']} · {c['change_status']}{forecast}", "",
                f"Requirement: {', '.join(reqs) or 'none in the data'} · target "
                f"{c['target_release'] or '-'} · requested {c['requested_date'] or '-'}  ",
                "Doc 07: " + "; ".join(x["citation"] for x in cites), ""]
        items = [r for r in group if r["item_type"] not in ("RUN", "REQUIREMENT")
                 or r["action"] != "NO_ACTION"]
        items.sort(key=lambda r: (r["scope"], ACTION_ORDER.index(r["action"]), r["item_type"], r["item_id"]))
        out += [table(items, ["scope", "action", "item_type", "item_id", "item_status",
                              "requirement", "detail"]), ""]
        runs = [r for r in group if r["item_type"] == "RUN"]
        if runs:
            out += [f"Runs (evidence, no action of their own): "
                    + ", ".join(f"{r['item_id']} {r['item_status']}" for r in runs), ""]

    if not what_if:
        out += ["## Stale tests", "",
                "STALE_VERSION: the last PASS is older than the requirement's effective date. "
                "STALE_CHANGE: the last PASS is older than the latest approved or implementing "
                "change on the requirement. STALE_UNDATED: one of those dates is missing, so the PASS "
                "can't be shown to be current. A PASS from any release counts.", ""]
        out += [table([{**s, "evidence": ", ".join(s["evidence"])} for s in stale],
                      ["rule", "test", "requirement", "detail", "evidence"]) if stale else "None.", ""]
    return "\n".join(out)


def _description(conn: Connection, change_id: str, what_if: tuple[str, str] | None,
                 project: str) -> str | None:
    if what_if:
        return f"{what_if[0]} on the {what_if[1]} domain"
    return conn.execute(text("SELECT c.change_description FROM requirement_change c "
                             "JOIN project p ON p.id = c.project_id AND p.key = :project "
                             "WHERE c.external_id = :c"), {"c": change_id, "project": project}).scalar()


def main() -> None:
    import argparse

    from delivery_assurance.db import get_engine

    parser = argparse.ArgumentParser(description="Change impact and stale tests (W6-01).")
    parser.add_argument("--change", action="append", help="a change ID, e.g. CR-011 (repeatable)")
    parser.add_argument("--release", help="only changes targeting this release, and stale tests "
                                          "on requirements in its scope")
    parser.add_argument("--what-if", nargs=2, metavar=("CHANGE_TYPE", "DOMAIN"),
                        help="a hypothetical change on every requirement in a domain")
    parser.add_argument("--project", default="REFERENCE", help="project key, e.g. DEMO (W8-02)")
    parser.add_argument("--out", help="write the report to this file instead of stdout")
    args = parser.parse_args()
    with get_engine().connect() as conn:
        report = render(conn, args.change, args.release, tuple(args.what_if) if args.what_if else None,
                        args.project)
    if args.out:
        with open(args.out, "w") as f:
            f.write(report)
    else:
        print(report, end="")


if __name__ == "__main__":
    main()
