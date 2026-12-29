"""Is this release ready, and what comes next?

A chat needs the answer, not the page: what blocks the release in full, the rest as counts, and the
one thing to do next. The web app has every reason."""

from collections import Counter

from delivery_assurance.mcp_server import core
from delivery_assurance.mcp_server.core import Refused, app_url, project_of, release_of, reply, text_tool
from delivery_assurance.readiness import IMPACT_ORDER, assess, decide
from delivery_assurance.risk_acceptance import can_accept
from delivery_assurance.web.next_steps import find_work
from delivery_assurance.web.reasons import count, reason_rows

LISTED = 25     # rows in the text; the web app has them all
LOGGED = "logged in "     # how web/reasons.py starts its note on a defect from another release
# One reason, in words, singular and plural. Rules that read the same are counted together.
WORDS = {"OPEN_S1_DEFECT": ("open defect",), "OPEN_S2_DEFECT": ("open defect",),
         "OPEN_MINOR_DEFECT": ("minor defect",),
         "UNCOVERED_P0": ("requirement without an active test", "requirements without an active test"),
         "UNCOVERED_RELEASE_BLOCKING": ("requirement without an active test", "requirements without an active test"),
         "UNCOVERED_P1": ("requirement without an active test", "requirements without an active test"),
         "CRITERION_NOT_TESTED": ("approved criterion without an active test", "approved criteria without an active test"),
         "LATEST_RUN_NOT_RUN": ("test with no run in this release", "tests with no run in this release"),
         "LATEST_RUN_FAIL": ("test whose latest run failed", "tests whose latest run failed"),
         "LATEST_RUN_BLOCKED": ("test whose latest run was blocked", "tests whose latest run was blocked"),
         "STALE_TEST": ("test that is out of date", "tests that are out of date"),
         "NO_SCOPE": ("release scope with nothing in it",),
         "UNCLEAR_CRITERIA": ("requirement with unclear criteria", "requirements with unclear criteria")}
IMPACTS = {"BLOCKED": "blocks the release", "REVIEW_REQUIRED": "needs a look but doesn't block",
           "ACCEPTED_RISK": "a person accepted the risk", "INFO": "for information"}
STEPS = {"CHECK_TEST": "check the drafted test", "CHECK_AC": "check the drafted criterion",
         "DRAFT_TEST": "draft a test from", "REWRITE": "rewrite the unclear criterion"}


def text_tools(server) -> None:
    @text_tool(server, "Release readiness")
    def get_readiness(release: str, project: str = "REFERENCE", rule: str = ""):
        """Whether a release can ship: the decision from fixed rules (READY, READY_WITH_RISK, REVIEW_REQUIRED
        or BLOCKED), what blocks it with record IDs, owners and whether a person may accept the risk, counts of
        the rest, and what to do next. This one call answers "is it ready?" and "what would unblock it?".
        rule: one rule from the counts, such as STALE_TEST, to list its reasons. Works for every project."""
        with core.reading() as conn:
            key = project_of(conn, project).key
            release = release_of(conn, release, key)
            result = assess(conn, release, key)
            rows = reason_rows(conn, release, result.reasons, key)
            work = find_work(conn, result, key)
        found, used = [], Counter()
        for r in result.reasons:                # reason_rows keeps the order within a rule
            row = rows[r["rule"]][used[r["rule"]]]
            used[r["rule"]] += 1
            found.append({"rule": r["rule"], "impact": r["impact"], "item": r["item"], "requirement": row.requirement,
                          "title": row.title, "priority": row.priority, "what": row.what, "owner": row.owner,
                          "detail": r["detail"], "more": row.more,
                          # A release name among the IDs reads as "this belongs to another release".
                          "evidence": [e for e in r["evidence"] if e not in (release, elsewhere(row.more))], "can_accept": can_accept(r)})
        link = app_url(f"/releases/{release}", key)
        if rule := rule.strip().upper():
            if not (chosen := [r for r in found if r["rule"] == rule]):
                raise Refused(f"{release} has no {rule} reason. It has: {', '.join(used) or 'none'}.")
            lines = [f"{release} ({key}): {rule} ({len(chosen)})", *(full(r) for r in chosen[:LISTED])]
            if len(chosen) > LISTED:
                lines.append(f"- and {len(chosen) - LISTED} more, in the web app")
            return reply("\n".join(lines), link=link)
        # The reasons behind the decision: those that block, or else those that need a look.
        main = next((i for i in ("BLOCKED", "REVIEW_REQUIRED", "ACCEPTED_RISK") if any(r["impact"] == i for r in found)),
                    "")
        data = {"project": key, "release": release, "decision": result.decision, "main": main,
                "headline": headline(found, main), "reasons": [r for r in found if r["impact"] == main],
                "rest": [{"impact": i, "count": sum(n.values()), "rules": n} for i in IMPACT_ORDER
                         if i != main and (n := Counter(r["rule"] for r in found if r["impact"] == i))],
                "steps": [{"kind": s.kind, "requirement": s.requirement, "title": s.title,
                           "drafts": [d.ref for d in s.drafts], "ac": s.ac} for s in work.mine if s.impact == main],
                "then": decide([r for r in result.reasons if r["impact"] != "BLOCKED"]),
                "notes": result.notes, "ambiguity": result.ambiguity}
        return reply(as_text(data), "readiness", data, link=link)


def headline(found: list[dict], main: str) -> str:
    """Such as "5 open defects and 4 requirements without an active test block it"."""
    if not main:
        return "Nothing stands in its way"
    kinds = Counter(WORDS.get(r["rule"], (f"{r['rule']} reason",)) for r in found if r["impact"] == main)
    parts = [count(n, *kind) for kind, n in kinds.items()]
    listed = " and ".join(filter(None, [", ".join(parts[:-1]), parts[-1]]))
    one = kinds.total() == 1
    return f"{listed} " + {"BLOCKED": "blocks it" if one else "block it",
                           "REVIEW_REQUIRED": "needs a look" if one else "need a look",
                           "ACCEPTED_RISK": "is an accepted risk" if one else "are accepted risks"}[main]


def elsewhere(more: str) -> str:
    """The other release a defect was logged in, or nothing."""
    return more.removeprefix(LOGGED) if more.startswith(LOGGED) else ""


def full(r: dict) -> str:
    accept = " A person may accept this risk." if r["can_accept"] else ""
    logged = f" Logged in {there}, and counts here too." if (there := elsewhere(r["more"])) else ""
    owner = f" Owner: {r['owner']}." if r["owner"] else ""
    about = r["item"] if r["item"] == r["requirement"] else f"{r['item']} · {r['requirement']}"
    return (f"- {about} {r['priority']} {r['title']}: {r['detail'].rstrip('.')}.{logged}{accept}{owner}"
            + (f" [{', '.join(r['evidence'])}]" if r["evidence"] else ""))


def as_text(d: dict) -> str:
    lines = [f"{d['release']} ({d['project']}): {d['decision']}. {d['headline']}.", ""]
    lines += [full(r) for r in d["reasons"][:LISTED]]
    if (more := len(d["reasons"]) - LISTED) > 0:
        lines.append(f"- and {more} more, in the web app")
    if d["main"] == "BLOCKED" and not all(r["can_accept"] for r in d["reasons"]):
        lines.append("Where it doesn't say that a person may accept the risk, nobody can: it has to be resolved.")
    if d["main"] == "BLOCKED":
        lines.append(f"If all of these were cleared and nothing else changed, the rules would say {d['then']}"
                     + (", not READY, because of the reasons below that need a look." if d["then"] == "REVIEW_REQUIRED"
                        else "."))
    if d["steps"]:
        lines += ["", "What a person can do next, in order:"]
        lines += [f"- {s['requirement']}: {STEPS[s['kind']]} {', '.join(s['drafts']) or s['ac']}" for s in d["steps"]]
    if d["rest"]:
        lines += ["", "Also on record (get_readiness with rule lists one):"]
        lines += [f"- {IMPACTS[g['impact']]}: " + ", ".join(f"{n} {rule}" for rule, n in g["rules"].items())
                  for g in d["rest"]]
    return "\n".join([*lines, "", *(n for n in [*d["notes"], d["ambiguity"]] if n)])
