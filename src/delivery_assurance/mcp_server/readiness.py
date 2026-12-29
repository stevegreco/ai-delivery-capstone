"""Is this release ready, and what comes next? The example the other slices follow."""

from collections import Counter

from mcp.server.apps import Apps

from delivery_assurance.mcp_server import core
from delivery_assurance.mcp_server.core import app_url, project_of, release_of, reply, view_tool
from delivery_assurance.readiness import IMPACT_ORDER, assess
from delivery_assurance.web.guided.next_steps import can_accept, find_work
from delivery_assurance.web.reasons import reason_rows

LISTED = 25     # reasons per rule in the text; the view has them all


def view_tools(apps: Apps) -> None:
    @view_tool(apps, "Release readiness")
    def get_readiness(release: str, project: str = "REFERENCE"):
        """Whether a release can ship: the decision from fixed rules (READY, READY_WITH_RISK, REVIEW_REQUIRED
        or BLOCKED), every reason with its record IDs, and what a person can do next. Works for every project."""
        with core.reading() as conn:
            key = project_of(conn, project).key
            release = release_of(conn, release, key)
            result = assess(conn, release, key)
            rows = reason_rows(conn, release, result.reasons, key)
            work = find_work(conn, result, key)
        groups, used = [], Counter()
        for r in result.reasons:                # reason_rows keeps the order within a rule
            row = rows[r["rule"]][used[r["rule"]]]
            used[r["rule"]] += 1
            group = next((g for g in groups if (g["impact"], g["rule"]) == (r["impact"], r["rule"])), None)
            if group is None:
                groups.append(group := {"impact": r["impact"], "rule": r["rule"], "rows": []})
            group["rows"].append({
                "requirement": row.requirement, "title": row.title, "priority": row.priority, "what": row.what,
                "more": row.more, "item": r["item"], "owner": row.owner, "step": row.step, "detail": r["detail"],
                "evidence": r["evidence"], "can_accept": can_accept(r), "acceptance": r.get("acceptance")})
        counts = Counter(r["impact"] for r in result.reasons)
        steps = [{"kind": s.kind, "requirement": s.requirement, "title": s.title, "priority": s.priority,
                  "impact": s.impact, "drafts": [d.ref for d in s.drafts], "ac": s.ac} for s in work.mine]
        data = {"project": key, "release": release, "decision": result.decision,
                "counts": {i: counts[i] for i in IMPACT_ORDER if counts[i]}, "groups": groups, "steps": steps,
                "notes": result.notes, "ambiguity": result.ambiguity}
        return reply(as_text(data), "readiness", data, link=app_url(f"/releases/{release}", key))


def as_text(d: dict) -> str:
    lines = [f"{d['release']} ({d['project']}): {d['decision']}",
             "Reasons: " + (", ".join(f"{n} {i}" for i, n in d["counts"].items()) or "none")]
    for g in d["groups"]:
        lines += ["", f"{g['impact']} · {g['rule']} ({len(g['rows'])})"]
        lines += [f"- {r['requirement']} {r['priority']} {r['title']}: {r['detail']}"
                  + (f" [{', '.join(r['evidence'])}]" if r["evidence"] else "") for r in g["rows"][:LISTED]]
        if (more := len(g["rows"]) - LISTED) > 0:
            lines.append(f"- and {more} more of the same")
    if d["steps"]:
        words = {"CHECK_TEST": "check drafted tests", "CHECK_AC": "check drafted criteria",
                 "DRAFT_TEST": "draft a test from", "REWRITE": "rewrite the unclear criterion"}
        lines += ["", "What a person can do next, in order:"]
        lines += [f"- {s['requirement']} ({s['impact']}): {words[s['kind']]} {', '.join(s['drafts']) or s['ac']}"
                  for s in d["steps"][:10]]
    return "\n".join([*lines, "", *(n for n in [*d["notes"], d["ambiguity"]] if n)])
