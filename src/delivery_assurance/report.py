"""Coverage report (W2-03, decision D6): the traceability queries as one Markdown page.

`uv run coverage-report` prints every release; `--release R26.10` prints one.
`--project SET_A` reports another project (W7-02); the default is REFERENCE.
Formatting only: every number here comes from a query in traceability.py.
"""

import argparse
from itertools import groupby

from delivery_assurance.db import get_engine
from delivery_assurance.traceability import ac_gaps, requirement_gaps, test_hygiene


def table(rows: list[dict], columns: list[str]) -> str:
    """A Markdown table; None prints as a dash."""
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    for row in rows:
        lines.append("| " + " | ".join("-" if row[c] is None else str(row[c])
                                        for c in columns) + " |")
    return "\n".join(lines)


def by_release(rows: list[dict]) -> dict[str, list[dict]]:
    return {rel: list(group) for rel, group in groupby(rows, key=lambda r: r["release"])}


def render(release: str | None, project: str = "REFERENCE") -> str:
    with get_engine().connect() as conn:
        req_rows = requirement_gaps(conn, release, project)
        ac_rows = ac_gaps(conn, release, project)
        hygiene = test_hygiene(conn, project)

    title = f"{release or 'all releases'}" + ("" if project == "REFERENCE" else f" ({project})")
    out = [f"# Coverage report: {title}", "",
           "Covered means at least one ACTIVE test linked by an ACTIVE trace link.", ""]
    req_by_rel, ac_by_rel = by_release(req_rows), by_release(ac_rows)

    for rel in sorted(set(req_by_rel) | set(ac_by_rel)):
        reqs, acs = req_by_rel.get(rel, []), ac_by_rel.get(rel, [])
        blocking = [r for r in reqs if r["release_blocking"]]
        gaps = [a for a in acs if a["category"] == "GAP"]
        drafts = [a for a in acs if a["category"] == "NOT_READY"]
        out += [f"## {rel}", "",
                f"- Requirements with no active test: **{len(reqs)}** "
                f"({len(blocking)} release-blocking)",
                f"- Approved ACs with no active test: **{len(gaps)}**",
                f"- Draft ACs (not ready to test): {len(drafts)}, "
                f"of which {sum(1 for a in drafts if a['active_tests'])} already have a test", ""]
        if reqs:
            out += ["### Requirement gaps", "",
                    table(reqs, ["requirement", "priority", "release_blocking",
                                 "linked_tests", "active_tests", "title"]), ""]
        if gaps:
            out += ["### Approved ACs with no active test", ""]
            for (req, prio), group in groupby(gaps, key=lambda a: (a["requirement"], a["priority"])):
                out.append(f"- {req} ({prio}): " + ", ".join(a["ac"] for a in group))
            out.append("")

    out += ["## Test hygiene (all releases)", ""]
    if hygiene:
        out.append(table(hygiene, ["test", "test_status", "issue", "requirements"]))
    else:
        out.append("No orphan tests and no non-active tests with active links.")
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Print the coverage report as Markdown.")
    parser.add_argument("--release", help="one release, e.g. R26.10 (default: all)")
    parser.add_argument("--project", default="REFERENCE", help="project key, e.g. SET_A")
    args = parser.parse_args()
    print(render(args.release, args.project), end="")


if __name__ == "__main__":
    main()
