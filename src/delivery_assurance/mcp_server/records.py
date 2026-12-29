"""Projects and releases, coverage, and the trail behind one record."""

from collections import Counter

from mcp.server.apps import Apps
from sqlalchemy import Connection, text

from delivery_assurance.mcp_server import core
from delivery_assurance.mcp_server.core import app_url, project_of, release_of, reply, view_tool
from delivery_assurance.readiness import BLOCKING_GAP_RULES, IMPACT_ORDER, assess
from delivery_assurance.traceability import (ac_gaps, requirement_chain, requirement_evidence, requirement_gaps,
                                             run_sql, test_hygiene, trace_upstream)
from delivery_assurance.web import items
from delivery_assurance.web.reasons import count, criteria_by_requirement, gap_rows

LISTED = 25     # rows per list in the text; the view has them all
FEW = 12        # tests, runs or criteria under one record
KINDS = {"REQ": "Requirement", "AC": "Acceptance criterion", "TC": "Test", "DEF": "Defect", "EX": "Test run",
         "TR": "Trace link"}


def view_tools(apps: Apps) -> None:
    @view_tool(apps, "Projects and releases")
    def list_projects():
        """Every project and its releases, each with its readiness decision, how many reasons are behind it,
        and how many requirements in scope have an active test. Start here when you don't know which
        projects or releases exist, or to compare them. Covers every project."""
        with core.reading() as conn:
            found = [{"key": p.key, "name": p.name, "releases": releases(conn, p.key)}
                     for p in core.web.projects(conn).values()]
        data = {"projects": found}
        return reply(projects_text(data), "releases", data, link=app_url("/projects"))

    @view_tool(apps, "Test coverage")
    def get_coverage(release: str, project: str = "REFERENCE"):
        """Which requirements in a release have an active test, by priority, and the gaps: requirements with
        none, approved acceptance criteria with none, draft criteria, tests that don't count yet and tests
        with no requirement. Works for every project. For why one item is a gap, use trace_item."""
        with core.reading() as conn:
            key = project_of(conn, project).key
            data = coverage(conn, release_of(conn, release, key), key)
        return reply(coverage_text(data), "coverage", data, link=app_url(f"/releases/{data['release']}/coverage", key))

    @view_tool(apps, "Trace one record")
    def trace_item(item: str, project: str = "REFERENCE"):
        """One record by its ID and everything it connects to: requirement, acceptance criteria, tests, each
        test's latest run, and defects, with the status of every record and link. Answers "why is REQ-059
        not covered?", "what does this defect affect?" and "when did this test last run?". Takes the ID of a
        requirement, criterion, test, defect, test run or trace link, in any project."""
        with core.reading() as conn:
            key = project_of(conn, project).key
            data = trace(conn, find(conn, item, key), key)
        return reply(trace_text(data), "trace", data, link=app_url(f"/items/{data['id']}", key))


# --- Projects and releases ------------------------------------------------------------------

def releases(conn: Connection, project: str) -> list[dict]:
    """The same figures as the web app's list of releases, newest first."""
    found = []
    for row in reversed(run_sql(conn, "releases", project=project)):
        result = assess(conn, row["release"], project)
        counts = Counter(r["impact"] for r in result.reasons)
        by_priority = run_sql(conn, "coverage_by_priority", release=row["release"], project=project)
        found.append({**row, "decision": result.decision, "covered": sum(p["covered"] for p in by_priority),
                      "counts": {i: counts[i] for i in IMPACT_ORDER if counts[i]}})
    return found


def projects_text(d: dict) -> str:
    lines = [f"{count(len(d['projects']), 'project')}. Covered means at least one active test on an active link."]
    for p in d["projects"]:
        lines += ["", f"{p['key']} ({p['name']})"]
        lines += [f"- {r['release']}: {r['decision']} · reasons: "
                  + (", ".join(f"{n} {i}" for i, n in r["counts"].items()) or "none")
                  + f" · {r['covered']} of {r['in_scope']} requirements in scope covered" for r in p["releases"]]
        if not p["releases"]:
            lines.append("- no releases")
    return "\n".join([*lines, "", "Next: get_readiness for the reasons, get_coverage for the gaps."])


# --- Coverage -------------------------------------------------------------------------------

def coverage(conn: Connection, release: str, project: str) -> dict:
    """What the web app's coverage page shows, from the same queries."""
    result = assess(conn, release, project)
    # Which gaps block is the readiness rule's answer. An accepted gap doesn't.
    blocking = {r["requirement"] for r in result.reasons
                if r["rule"] in BLOCKING_GAP_RULES and r["impact"] == "BLOCKED"}
    gaps, acs = requirement_gaps(conn, release, project), ac_gaps(conn, release, project)
    hygiene = [{**t, "title": (t["title"] or "").replace("_", " ")} for t in test_hygiene(conn, project)]
    by_priority = [{**p, "blocking": sum(g["priority"] == p["priority"] and g["requirement"] in blocking for g in gaps)}
                   for p in run_sql(conn, "coverage_by_priority", release=release, project=project)]

    def rows(blocks: bool) -> list[dict]:
        return [{"requirement": r.requirement, "title": r.title, "priority": r.priority, "what": r.what,
                 "more": r.more, "owner": r.owner}
                for r in gap_rows(conn, [g for g in gaps if (g["requirement"] in blocking) == blocks], project)]

    return {"project": project, "release": release, "decision": result.decision, "by_priority": by_priority,
            "in_scope": sum(p["in_scope"] for p in by_priority), "covered": sum(p["covered"] for p in by_priority),
            "blocking": rows(True), "others": rows(False),
            "approved": criteria_by_requirement(conn, [a for a in acs if a["category"] == "GAP"], "test", project),
            "drafts": criteria_by_requirement(conn, [a for a in acs if a["category"] == "NOT_READY"], "ac", project),
            "inactive": [t for t in hygiene if t["issue"] == "NOT_ACTIVE_LINKED"],
            "orphans": [t for t in hygiene if t["issue"] == "ORPHAN"]}


def listed(rows: list, line, most: int = LISTED) -> list[str]:
    left = len(rows) - most
    return [f"- {line(r)}" for r in rows[:most]] + ([f"- and {left} more"] if left > 0 else [])


def coverage_text(d: dict) -> str:
    lines = [f"{d['release']} ({d['project']}): {d['covered']} of {d['in_scope']} requirements in scope have an active "
             f"test. Readiness: {d['decision']}.", "Only an active test on an active link counts.", ""]
    if not d["in_scope"]:
        lines.append("Nothing is in scope for this release, so there is nothing to cover.")
    lines += [f"- {p['priority']}: {p['covered']} of {p['in_scope']} covered"
              + (f", {p['uncovered']} missing, {p['blocking']} blocking the release" if p["uncovered"] else "")
              for p in d["by_priority"]]
    for title, rows in (("Requirements with no active test that block the release", d["blocking"]),
                        ("Requirements with no active test that don't block it", d["others"])):
        if rows:
            lines += ["", f"{title} ({len(rows)})"]
            lines += listed(rows, lambda r: f"{r['requirement']} {r['priority']} {r['title']}: {r['what']}. "
                                            f"{r['more']}")
    for title, groups in (("Approved criteria with no active test", d["approved"]),
                          ("Draft criteria, not agreed yet, so not counted as gaps", d["drafts"])):
        if groups:
            lines += ["", f"{title} ({sum(len(g['criteria']) for g in groups)}, by requirement)"]
            lines += listed(groups, lambda g: f"{g['requirement']} {g['priority']}: "
                                              + ", ".join(c["ac"] for c in g["criteria"]))
    for title, tests in (("Tests that aren't active, in all releases", d["inactive"]),
                         ("Tests with no requirement, in all releases", d["orphans"])):
        if tests:
            lines += ["", f"{title} ({len(tests)})"]
            lines += listed(tests, lambda t: f"{t['test']} {t['test_status']} for {t['requirements'] or 'none'}", FEW)
    return "\n".join(lines)


# --- One record -----------------------------------------------------------------------------

ANYWHERE = " UNION ALL ".join(
    f"SELECT '{kind}' AS kind, x.external_id AS id, p.key AS project FROM {table} x "
    "JOIN project p ON p.id = x.project_id WHERE lower(x.external_id) = lower(:item)"
    for kind, table in {**items.TABLES, "RELEASE": "release", "CR": "requirement_change"}.items())


def find(conn: Connection, item: str, project: str) -> str:
    """The ID as the project writes it. Refuses with where to look instead."""
    item = item.strip()
    rows = conn.execute(text(ANYWHERE), {"item": item}).all()
    here = sorted((r for r in rows if r.project == project), key=lambda r: r.id != item)    # exact match first
    if found := next((r.id for r in here if r.kind in items.TABLES), None):
        return found
    if here:
        kind, name, _ = here[0]
        raise core.Refused(f"{name} is a release. Use get_readiness or get_coverage." if kind == "RELEASE"
                           else f"{name} is a change. Use get_change_impact.")
    if others := sorted({r.project for r in rows}):
        raise core.Refused(f"{project} has no {item}. There is one in {', '.join(others)}: name that project.")
    example = conn.execute(text("SELECT min(r.external_id) FROM requirement r JOIN project p ON p.id = r.project_id "
                                "WHERE p.key = :project"), {"project": project}).scalar()
    raise core.Refused(f"{project} has no record {item}. Give the ID of a requirement, criterion, test, defect, "
                       "test run or trace link" + (f"; its requirements look like {example}" if example else "")
                       + ". get_coverage lists IDs for a release.")


def reasons_naming(conn: Connection, item: str, project: str) -> list[dict]:
    """Every readiness reason about this item or with it as evidence, as on the web app's item page
    (web/app.py has the same few lines; importing that module would start the web app)."""
    return [{"release": rel["release"], "impact": r["impact"], "rule": r["rule"], "requirement": r["requirement"],
             "detail": r["detail"], "evidence": r["evidence"]}
            for rel in run_sql(conn, "releases", project=project) for r in assess(conn, rel["release"], project).reasons
            if item == r["requirement"] or item in r["evidence"]]


def scope(conn: Connection, requirement: str, project: str) -> list[dict]:
    return [dict(r) for r in conn.execute(text("""
        SELECT rel.external_id AS release, rs.release_blocking FROM release_scope rs
        JOIN release rel ON rel.id = rs.release_id
        JOIN requirement r ON r.id = rs.requirement_id
        JOIN project p ON p.id = r.project_id AND p.key = :project
        WHERE r.external_id = :requirement AND rs.in_scope ORDER BY 1"""),
        {"requirement": requirement, "project": project}).mappings()]


def path_down(conn: Connection, requirement: str, project: str) -> list[dict]:
    """The requirement's criteria and tests, one row per pair, with each test's latest run."""
    runs = {r["test"]: r for r in requirement_evidence(conn, requirement, project)}
    return [row | runs.get(row["test"], {}) for row in requirement_chain(conn, requirement, project)]


def trace(conn: Connection, item: str, project: str) -> dict:
    rec = items.record(conn, item, project)
    kind, fields = rec["kind"], rec["fields"]
    related = items.related(conn, item, kind, project)
    d = {"project": project, "id": item, "kind": kind, "kind_name": KINDS[kind],
         "title": fields.get("title") or fields.get("criterion") or fields.get("summary") or "",
         "fields": fields,
         "source": f"{rec['source_file']}, row {fields.get('source_row')}" if rec["source_file"] else "",
         "reasons": reasons_naming(conn, item, project), "scope": [], "criteria": None, "tests": None, "up": None,
         "runs": None, "defects": None, "verdict": ""}
    rows = []
    if kind == "REQ":
        rows = path_down(conn, item, project)
        trail = items.trail(conn, item, rows, project)
        d["scope"], d["defects"] = scope(conn, item, project), trail["defects"]
    elif kind == "AC":
        parent = related[0]["item"]
        rows = [r for r in path_down(conn, parent, project) if r["ac"] == item]
        trail = items.trail(conn, parent, rows, project)
        d["scope"] = scope(conn, parent, project)
    elif kind in ("TC", "DEF", "EX", "TR"):
        test = item if kind == "TC" else next((r["item"] for r in related if r["label"] == "Test"), None)
        # A run and a link reach the requirement through their test. A defect may have no test.
        if start := item if kind == "DEF" else test:
            d["up"] = trace_upstream(conn, start, project)
        if test:
            d["runs"] = items.test_runs(conn, test, project)
            d["defects"] = items.test_defects(conn, test, project)
            d["test"] = test
    ids = [r["item"] for r in related]
    ids += [r[k] for r in [*rows, *(d["up"] or [])] for k in ("ac", "test", "requirement")]
    titles = items.titles(conn, ids, project)
    d["related"] = [{**r, "title": titles.get(r["item"], "")} for r in related]
    d["up"] = d["up"] and [{**r, "title": titles.get(r["requirement"], "")} for r in d["up"]]
    if kind in ("REQ", "AC"):
        d["tests"] = [test_row(r, titles, trail["active"]) for r in rows if r["test"]]
        d["criteria"] = [{"ac": ac, "status": next(r["ac_status"] for r in rows if r["ac"] == ac),
                          "text": titles.get(ac, "")} for ac in trail["acs"]]
        d["verdict"] = verdict(item, kind, d["tests"], trail)
        d["verdict_covered"] = bool(trail["active"])
    return d


def test_row(r: dict, titles: dict, active: list[str]) -> dict:
    return {"ac": r["ac"], "test": r["test"], "title": titles.get(r["test"], ""), "status": r["test_status"],
            "link": r["link"], "link_status": r["link_status"], "counts": r["test"] in active,
            "run_count": r.get("run_count", 0), "run": r.get("latest_run"), "outcome": r.get("latest_outcome"),
            "release": r.get("latest_release"), "ran": r.get("latest_run_at"),
            "environment": r.get("latest_environment"), "build": r.get("latest_build"),
            "evidence": r.get("latest_evidence"), "defects": r["defects"].split(", ") if r.get("defects") else []}


def verdict(item: str, kind: str, tests: list[dict], trail: dict) -> str:
    """Whether it is covered and why, in words. items.trail says which tests count."""
    if active := trail["active"]:
        tests_that_count = count(len(active), "active test on an active link", "active tests on active links")
        return (f"{item} is covered: {tests_that_count} ({', '.join(active[:FEW])}"
                + (f" and {len(active) - FEW} more)." if len(active) > FEW else ")."))
    if tests:
        label, on = core.web.label, "ACTIVE"
        why = [f"{t['test']} ({label(t['status']).lower()}"
               + (f", its link {t['link']} is {label(t['link_status']).lower()}" if t["link_status"] != on else "")
               + ")" for t in tests]
        return (f"{item} is not covered. {count(len(trail['tests']), 'test is', 'tests are')} linked, but none counts: "
                + ", ".join(why[:FEW]) + (f" and {len(why) - FEW} more" if len(why) > FEW else "")
                + ". Only an active test on an active link counts, whatever its runs show.")
    if kind == "AC":
        return f"{item} is not covered: no test is linked to it."
    approved = len(trail["approved"])
    return (f"{item} is not covered: no test is linked to it. "
            + (f"{count(len(trail['acs']), 'criterion is', 'criteria are')} written, {approved} approved."
               if trail["acs"] else "It has no acceptance criteria either."))


def ran(outcome: str | None, run: str | None, *where) -> str:
    return f"{outcome} in {run} ({', '.join(str(w) for w in where if w)})" if run else "never run"


def when(moment) -> str:
    return f"{moment:%Y-%m-%d}" if moment else "no date given"


SHOWN_FIELDS = ("priority", "severity", "status", "approval_status", "outcome", "version", "effective_date", "owner",
                "owner_team", "domain", "requirement_type", "criterion_type", "test_type", "link_type", "origin",
                "environment", "build_id", "executed_at", "source_section")


def trace_text(d: dict) -> str:
    f = d["fields"]
    lines = [f"{d['kind_name']} {d['id']} ({d['project']}): {d['title']}".rstrip(": ")]
    if d["verdict"]:
        lines.append(d["verdict"])
    lines.append(" · ".join(f"{k.replace('_', ' ')}: {f[k]}" for k in SHOWN_FIELDS if k in f))
    lines += [f[k] for k in ("description",) if f.get(k)]
    lines += [f"{r['label']}: {r['item']} {r['title']}".rstrip() for r in d["related"]]
    if d["scope"]:
        lines.append("In scope for: " + ", ".join(
            s["release"] + (" (release-blocking)" if s["release_blocking"] else "") for s in d["scope"]))
    elif d["kind"] in ("REQ", "AC"):
        lines.append("Not in scope for any release.")
    if d["criteria"] is not None:
        def test(t: dict) -> str:
            return (f"  - {t['test']} {t['status']}, link {t['link']} {t['link_status']}, "
                    f"{'counts' if t['counts'] else 'does not count'} as coverage; latest run: "
                    + ran(t["outcome"], t["run"], t["release"], when(t["ran"]), t["environment"], t["build"])
                    + (f"; defects: {', '.join(t['defects'])}" if t["defects"] else ""))
        if d["kind"] == "REQ":
            lines += ["", f"Criteria and tests ({len(d['criteria'])} criteria)"]
        else:
            lines += ["", f"Tests ({len(d['tests'])})"]
        groups = [(f"- {c['ac']} {c['status']}" + (f": {c['text']}" if c["ac"] != d["id"] else ""), c["ac"])
                  for c in d["criteria"]]
        if any(t["ac"] is None for t in d["tests"]):
            groups.append(("- Linked to the requirement itself", None))
        for heading, ac in groups[:LISTED]:
            under = [t for t in d["tests"] if t["ac"] == ac]
            lines += [heading, *([test(t) for t in under[:FEW]] or ["  - no test linked"])]
            if len(under) > FEW:
                lines.append(f"  - and {len(under) - FEW} more tests")
        if len(groups) > LISTED:
            lines.append(f"- and {len(groups) - LISTED} more criteria")
    if d["up"] is not None:
        lines += ["", "Leads up to"]
        lines += listed([u for u in d["up"] if u["requirement"]], lambda u: (
            f"{u['requirement']} {u['priority']} {u['title']}, in scope for {u['releases'] or 'no release'}"
            + (f"; through {u['test']} {u['test_status']}" if u["test"] else "")
            + (f", link {u['link']} {u['link_status']}" if u["link"] else "")
            + (f", criterion {u['ac']} {u['ac_status']}" if u["ac"] else "")))
        if not any(u["requirement"] for u in d["up"]):
            lines.append("- No requirement: no trace link reaches one, so it proves nothing about coverage.")
    if d["runs"] is not None:
        lines += ["", f"Runs of {d['test']}, newest first ({len(d['runs'])})"]
        lines += listed(d["runs"], lambda r: ran(r["outcome"], r["run"], r["release"], when(r["executed_at"]),
                                                 r["environment"], r["build_id"]), FEW) or ["- never run"]
    if d["defects"] is not None:
        about = "Open defects" if d["kind"] == "REQ" else f"Defects against {d['test']}"
        lines += ["", f"{about} ({len(d['defects'])})"]
        lines += listed(d["defects"], lambda x: f"{x['defect']} {x['severity']} {x['status']} {x.get('summary') or ''}"
                        .rstrip(), FEW) or ["- none"]
    lines += ["", "What it does to a release"]
    lines += listed(d["reasons"], lambda r: f"{r['release']}: {r['impact']} · {r['rule']}: {r['detail']}"
                    + (" (rated by an AI model, never affects the decision)" if r["rule"] == "UNCLEAR_CRITERIA" else "")
                    + (f" [{', '.join(r['evidence'])}]" if r["evidence"] else ""), FEW) \
        or ["- no readiness rule names it"]
    return "\n".join([*lines, *(["", f"Source: {d['source']}"] if d["source"] else [])])
