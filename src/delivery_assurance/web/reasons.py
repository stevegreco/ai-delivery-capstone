"""Readiness reasons and coverage gaps as rows a person can act on: what is wrong, who or
where, and one link to the next step.

Display only. The readiness SQL decides which rows exist; this looks up the records they
name, so a row can say more than the rule's own `detail` line.
"""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from urllib.parse import quote

from sqlalchemy import Connection, text

from delivery_assurance import defect_log, test_log
from delivery_assurance.review_queue import ac_rows, item_ref, test_rows
from delivery_assurance.risk_acceptance import can_accept
from delivery_assurance.web import items
from delivery_assurance.web.core import DRAFTING, PROJECT, href_for, in_project, label

SEVERITY = {"S1": "Critical", "S2": "High-severity", "S3": "Medium-severity", "S4": "Low-severity"}
# What a person does about a defect. An S2 can also be accepted as a risk, never an S1.
DEFECT_STEP = {"OPEN_S1_DEFECT": "Fix and close the defect",
               "OPEN_S2_DEFECT": "Fix and close the defect"}
# What a person does about a run, in the team's own tools.
RUN_STEP = {"LATEST_RUN_FAIL": "Find out why it failed", "LATEST_RUN_BLOCKED": "Unblock it and run it again",
            "LATEST_RUN_NOT_RUN": "Run it in this release", "STALE_TEST": "Check it still holds, or run it again"}
OUTCOME = {"FAIL": "Latest run failed", "BLOCKED": "Latest run was blocked", "NOT_RUN": "Marked as not run"}


@dataclass
class Row:
    requirement: str
    title: str
    priority: str
    what: str            # what is wrong
    more: str            # where it happened, or why
    action: str          # an item ID, or a verb
    href: str
    anchor: str = ""     # the first row of a rule, so other pages can link to the rule
    impact: str = ""     # the reason's impact; ACCEPTED_RISK rows are shown apart (W6-02)
    item: str = ""       # the ID the row is about: a defect, a test or the requirement itself
    owner: str = ""      # the team that owns that defect or requirement
    step: str = ""       # what to do next in words, when there is no page that does it
    rule: str = ""
    name: str = ""       # the item's own title, when the item isn't the requirement
    can_accept: bool = False     # a person may accept it as a risk
    short: str = ""      # `more` in fewer words, for the page; the rule's own words stay in `more`


def stale_words(detail: str) -> str:
    """Such as "Last passed on 2026-12-01, before CR-901 and version 2.0", from the rule's own words."""
    day = re.search(r" on (\d{4}-\d\d-\d\d) ", detail)
    since = [f"version {version.rstrip(',')}" if version else record
             for record, version in re.findall(r"predates (\S+)(?: v(\S+))?", detail)]
    return f"Last passed on {day[1]}, before {' and '.join(since)}" if day and since else ""


def count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def owners(conn: Connection, reqs: list[str], project: str) -> dict[str, str]:
    """The team that owns each requirement, where the records name one."""
    return {r["id"]: r["owner"] for r in conn.execute(text("""
        SELECT r.external_id AS id, r.owner FROM requirement r
        JOIN project p ON p.id = r.project_id AND p.key = :project
        WHERE r.external_id = ANY(:reqs) AND r.owner IS NOT NULL"""),
        {"project": project, "reqs": sorted(set(reqs))}).mappings()}


def reason_rows(conn: Connection, release: str, reasons: list[dict], project: str) -> dict[str, list[Row]]:
    """Every reason as a row, by rule."""
    titles = items.titles(conn, [i for r in reasons for i in (r["requirement"], r["item"])], project)
    owner = owners(conn, [r["requirement"] for r in reasons], project)
    ids = [e for r in reasons for e in r["evidence"]]
    defects = {d["id"]: d for d in conn.execute(text("""
        SELECT d.external_id AS id, d.severity, d.status, d.owner_team, r.domain, rel.external_id AS logged
        FROM defect d
        JOIN requirement r ON r.id = d.requirement_id
        JOIN project p ON p.id = r.project_id AND p.key = :project
        JOIN release rel ON rel.id = d.release_id
        WHERE d.external_id = ANY(:ids)"""), {"project": project, "ids": ids}).mappings()}
    runs = {e["id"]: e for e in conn.execute(text("""
        SELECT e.external_id AS id, e.outcome, e.environment, e.build_id
        FROM test_execution e
        JOIN test_case t ON t.id = e.test_case_id
        JOIN project p ON p.id = t.project_id AND p.key = :project
        WHERE e.external_id = ANY(:ids)"""), {"project": project, "ids": ids}).mappings()}
    gaps = {g.requirement: g for g in gap_rows(
        conn, [r for r in reasons if r["rule"].startswith("UNCOVERED")], project)}

    drafted = {r["source_ac"]: item_ref("test", r["id"]) for r in reversed(test_rows(conn, project=project))
               } if any(r["rule"] == "CRITERION_NOT_TESTED" for r in reasons) else {}
    last = {e["test"]: e["action"] for e in test_log.history(conn, project) if e["action"] != "RESULT"}

    def next_step(rule: str, req: str, about: str) -> dict:
        """Where people may record results, a reason about a test leads to it on the requirement's page."""
        if rule == "CRITERION_NOT_TESTED" and project in DRAFTING:
            return ({"action": "Review draft", "href": f"/review/{drafted[about]}"} if about in drafted
                    else {"action": "Draft tests", "href": f"/draft/test/{about}"})
        if rule in DEFECT_STEP and project in defect_log.PROJECTS:
            return {"action": "Mark as fixed", "href": f"{href_for(about, project)}#act"}
        if project not in test_log.PROJECTS or rule not in RUN_STEP:
            return {}
        verb = "Record a result" if rule != "STALE_TEST" or last.get(about) == "KEEP" else "Retire or keep it"
        return {"action": verb, "href": f"{href_for(req, project)}?release={quote(release)}#test-{quote(about)}"}

    def row(reason: dict) -> Row:
        req = reason["requirement"]
        if reason["rule"] == "NO_SCOPE":     # about the release, not a requirement (W7-03)
            return Row(release, "Release scope", "release", reason["detail"], "", "Explore",
                       in_project(f"/traceability?release={quote(release)}", project), item=release)
        a = reason.get("acceptance")
        if req in gaps and reason["rule"].startswith("UNCOVERED"):
            if not a:
                return gaps[req]
            # An accepted P0 gap keeps the gap's own words, with who accepted it first.
            note = f"accepted by {a['accepted_by']} ({a['id']}): {a['reason']}"
            return replace(gaps[req], more=" · ".join(m for m in (note, gaps[req].more) if m))
        about = reason["evidence"][0]        # the defect or the test this reason is about
        team, step = owner.get(req, ""), RUN_STEP.get(reason["rule"], "")
        if reason["rule"] == "STALE_TEST":    # W6-02: its own words say which change it predates
            what = ("Last pass can't be shown to be current" if reason["signals"] == ["STALE_UNDATED"]
                    else "Last pass predates a requirement change")
            more = [reason["detail"].split(" is stale: ", 1)[-1]]
        elif reason["rule"] == "UNCLEAR_CRITERIA":   # W8-02: which criteria; the requirement's page says why
            what, more = reason["detail"].partition(". ")[0], [", ".join(reason["criteria"])]
        elif reason["rule"] == "CRITERION_NOT_TESTED":   # W8-27
            what, more = "This criterion has no active test", []
        elif d := defects.get(about):
            area = f" {d['domain'].lower()}" if d["domain"] else ""
            state = "being fixed" if d["status"] == "IN_PROGRESS" else "open"
            what = f"{SEVERITY.get(d['severity'], d['severity'])}{area} defect, {state}"
            more = [f"logged in {d['logged']}" if d["logged"] != release else None]
            team, step = d["owner_team"] or "", "" if a else DEFECT_STEP.get(reason["rule"], "")
        elif run := next((runs[e] for e in reason["evidence"] if e in runs), None):
            what = OUTCOME.get(run["outcome"], label(run["outcome"]))
            more = [run["environment"], run["build_id"]]
        elif reason["rule"].startswith("LATEST_RUN"):
            what, more = "No run recorded", ["in this release"]
        else:                                # a rule this page doesn't know: show its own words
            what, more = reason["detail"], []
        if a:                                # W6-02: who accepted the risk, and why
            more = [f"accepted by {a['accepted_by']} ({a['id']}): {a['reason']}", *more]
        found = Row(req, titles.get(req, req), reason["priority"], what,
                    " · ".join(m for m in more if m), about, href_for(about, project),
                    item=about, owner=team, step=step)
        if reason["rule"] == "STALE_TEST" and not a:
            found.short = stale_words(reason["detail"])
        return replace(found, **next_step(reason["rule"], req, about))

    found: dict[str, list[Row]] = defaultdict(list)
    anchored: set[tuple[str, str]] = set()
    for reason in reasons:
        r = row(reason)
        r.impact, r.rule, r.can_accept = reason["impact"], reason["rule"], can_accept(reason)
        r.name = titles.get(r.item, "") if r.item != r.requirement else ""
        # One anchor per (impact, rule): a rule with accepted and blocking rows shows in two sections.
        if (reason["impact"], reason["rule"]) not in anchored:
            anchored.add((reason["impact"], reason["rule"]))
            r.anchor = f"{reason['impact']}-{reason['rule']}"
        found[reason["rule"]].append(r)
    return dict(found)


@dataclass
class GapWork:
    """What a requirement with no active test already has: the facts its next step depends on."""
    tests: list[dict]            # linked tests, none of them active: id, status
    criteria: list[dict]         # id, status
    test_drafts: list[str]       # AI drafts waiting for a decision, as review refs
    ac_drafts: list[str]

    @property
    def approved(self) -> list[str]:
        return [c["id"] for c in self.criteria if c["status"] == "APPROVED"]


def gap_work(conn: Connection, reqs: list[str], project: str) -> dict[str, GapWork]:
    """Only a project in DRAFTING has drafts."""
    found = {r: GapWork([], [], [], []) for r in reqs}
    for r in conn.execute(text("""
            SELECT DISTINCT r.external_id AS requirement, t.external_id AS id, t.status
            FROM requirement r
            JOIN project p ON p.id = r.project_id AND p.key = :project
            JOIN trace_link l ON l.requirement_id = r.id
            JOIN test_case t ON t.id = l.test_case_id
            WHERE r.external_id = ANY(:reqs) AND t.status <> 'RETIRED' ORDER BY 1, 2"""), {"project": project, "reqs": reqs}).mappings():
        found[r["requirement"]].tests.append(r)
    for r in conn.execute(text("""
            SELECT r.external_id AS requirement, a.external_id AS id, a.status
            FROM requirement r
            JOIN project p ON p.id = r.project_id AND p.key = :project
            JOIN acceptance_criterion a ON a.requirement_id = r.id AND a.status <> 'SUPERSEDED'
            WHERE r.external_id = ANY(:reqs) ORDER BY 1, 2"""), {"project": project, "reqs": reqs}).mappings():
        found[r["requirement"]].criteria.append(r)
    if project in DRAFTING:
        drafts = {kind: defaultdict(list) for kind in ("test", "ac")}
        for kind, rows in (("test", test_rows(conn, project=project)), ("ac", ac_rows(conn, project=project))):
            for r in rows:
                drafts[kind][r["source_ac"]].append(item_ref(kind, r["id"]))
        for work in found.values():
            work.test_drafts = [ref for a in work.criteria for ref in drafts["test"][a["id"]]]
            work.ac_drafts = [ref for a in work.criteria for ref in drafts["ac"][a["id"]]]
    return found


def gap_rows(conn: Connection, gaps: list[dict], project: str) -> list[Row]:
    """Requirements with no active test, each with the nearest next step: review the AI drafts
    that already wait, look at the tests that aren't active, draft one, or clarify the criteria.
    AI drafts for the projects in DRAFTING only, so elsewhere the step is the requirement."""
    reqs = [g["requirement"] for g in gaps]
    titles, owner = items.titles(conn, reqs, project), owners(conn, reqs, project)
    work, drafting = gap_work(conn, reqs, project), project in DRAFTING

    def step(req: str) -> tuple[str, str, str, str]:
        """what, more, action, href"""
        linked, acs = work[req].tests, work[req].criteria
        see = ("See requirement", href_for(req, project))
        names = " and ".join(t["id"] for t in linked) if len(linked) < 3 else count(len(linked), "test")
        if all(t["status"] == "NEEDS_REVIEW" for t in linked):
            not_active = f"{names} still {'needs' if len(linked) == 1 else 'need'} review"
        else:
            not_active = f"{names}: " + ", ".join(sorted({label(t["status"]).lower() for t in linked}))
        if waiting := work[req].test_drafts:
            return (count(len(waiting), "AI-drafted test") + " to review",
                    not_active if linked else "No other test is written",
                    "Review drafts" if len(waiting) > 1 else "Review draft", f"/review/{waiting[0]}")
        if linked:
            none = {1: "not active", 2: "neither active"}.get(len(linked), "none active")
            return (f"{count(len(linked), 'test')} written, {none}", not_active,
                    "See tests" if len(linked) > 1 else "See test", href_for(req, project) + "#tests")
        if approved := len(work[req].approved):
            return ("No test written", count(approved, "approved criterion is", "approved criteria are")
                    + " ready for one", *(("Draft tests", f"/draft?q={req}#tests") if drafting else see))
        if waiting := work[req].ac_drafts:
            return ("No test written", count(len(waiting), "clearer criterion", "clearer criteria")
                    + " to review first", "Review drafts", f"/review/{waiting[0]}")
        if acs:
            return ("No test written", ("Its criterion is still a draft" if len(acs) == 1 else
                    f"Its {len(acs)} criteria are still drafts") + ", so start there",
                    *(("Clarify criteria", f"/draft?q={req}#criteria") if drafting else see))
        return "No test written", "It has no acceptance criteria either", *see

    return [Row(g["requirement"], titles.get(g["requirement"], g["requirement"]), g["priority"],
                *step(g["requirement"]), item=g["requirement"], owner=owner.get(g["requirement"], ""))
            for g in gaps]


def criteria_by_requirement(conn: Connection, rows: list[dict], kind: str, project: str) -> list[dict]:
    """Criteria from ac_gaps, grouped by requirement, worst priority first. `kind` says which
    AI drafts to count as already waiting for each: "test" or "ac"."""
    words = items.titles(conn, [r["ac"] for r in rows] + [r["requirement"] for r in rows], project)
    waiting = Counter(r["source_ac"] for r in (test_rows if kind == "test" else ac_rows)(conn, project=project)
                      if project in DRAFTING)    # the others have no drafts to review
    groups: dict[str, dict] = {}
    for r in sorted(rows, key=lambda r: (r["priority"], r["requirement"])):
        group = groups.setdefault(r["requirement"], {
            "requirement": r["requirement"], "priority": r["priority"],
            "title": words.get(r["requirement"], r["requirement"]), "criteria": []})
        group["criteria"].append({**r, "text": words.get(r["ac"], ""), "waiting": waiting[r["ac"]]})
    return list(groups.values())
