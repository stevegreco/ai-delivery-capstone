"""Explore data: browse all requirements, acceptance criteria, tests and defects, and see how they connect.

Display only: every decision still comes from readiness.py and traceability.py. A requirement's
status label is the worst impact the readiness rules give it in the chosen release (W6-02 D9);
with "All releases" there is no label, because readiness exists only per release. This module lets a
person browse the full project graph (covered and passing items as well as gaps) and jump straight
to drafting criteria or tests wherever a gap appears.
"""

from collections import defaultdict
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import Connection, text

from delivery_assurance.readiness import IMPACT_ORDER, assess
from delivery_assurance.web.core import chosen_release, db, in_project, known_project, page

router = APIRouter(prefix="/p/{project}/traceability")

VIEWS = ("tree", "requirements", "acs", "tests", "defects")
PRIORITIES = ("P0", "P1", "P2", "P3")
HEALTH_OPTIONS = (
    ("all", "All statuses"),
    ("issues", "Blocked or needs attention"),
    ("gaps", "Missing active test"),
    ("defects", "Has open defects"),
    ("accepted", "Risk accepted"),
    ("healthy", "No issues found by the rules"),
)
# Filters that read the readiness label, so they need one release.
LABEL_FILTERS = ("issues", "accepted", "healthy")

# Worst readiness impact for a requirement -> (health, label, badge variant). INFO and no
# reason at all read the same: the rules found nothing that changes the decision. That is
# not "covered and passing": P2/P3 requirements aren't checked for tests or runs.
LABELS = {
    "BLOCKED": ("blocked", "Blocked", "danger"),
    "REVIEW_REQUIRED": ("attention", "Needs attention", "warning"),
    "ACCEPTED_RISK": ("accepted", "Risk accepted", "default"),
    None: ("healthy", "No issues found by the rules", "success"),
}


def readiness_labels(conn: Connection, release: str, project: str) -> dict[str, str | None]:
    """Each requirement with a non-INFO reason in the release -> its worst impact, straight from
    the readiness rules. Requirements not listed have none."""
    worst: dict[str, str] = {}
    for r in assess(conn, release, project).reasons:
        if r["impact"] == "INFO":
            continue
        current = worst.get(r["requirement"])
        if current is None or IMPACT_ORDER.index(r["impact"]) < IMPACT_ORDER.index(current):
            worst[r["requirement"]] = r["impact"]
    return worst


def _norm_release(release: str | None, valid: list[str], fallback: str) -> str:
    """Resolve release filter: 'all' means all releases, None inherits the sidebar's active release."""
    if release == "all":
        return ""
    if release in valid:
        return release
    return fallback if (release is None and fallback in valid) else ""


def load_explorer(conn: Connection, release: str, project: str) -> dict:
    """Load requirements, ACs, tests (with latest runs) and defects for one release or all releases."""
    rel = release or None

    req_rows = conn.execute(text("""
        SELECT r.id, r.external_id, r.title, r.description, r.priority, r.status, r.domain, r.version,
               bool_or(rs.release_blocking) FILTER (WHERE rs.in_scope) AS release_blocking,
               array_remove(array_agg(DISTINCT rel.external_id ORDER BY rel.external_id)
                            FILTER (WHERE rs.in_scope), NULL) AS releases
        FROM requirement r
        JOIN project p ON p.id = r.project_id AND p.key = :project
        LEFT JOIN release_scope rs ON rs.requirement_id = r.id
        LEFT JOIN release rel ON rel.id = rs.release_id
        WHERE CAST(:release AS text) IS NULL
           OR EXISTS (
               SELECT 1 FROM release_scope rs2
               JOIN release rel2 ON rel2.id = rs2.release_id
               WHERE rs2.requirement_id = r.id AND rs2.in_scope AND rel2.external_id = :release
           )
        GROUP BY r.id
        ORDER BY r.priority, r.external_id
    """), {"project": project, "release": rel}).mappings().all()

    req_ids = [r["id"] for r in req_rows]
    reqs_by_id: dict[int, dict] = {}
    for r in req_rows:
        item = dict(r)
        item["release_blocking"] = bool(item["release_blocking"])
        item["releases"] = list(item["releases"] or [])
        item["acs"] = []
        item["direct_tests"] = []
        item["defects"] = []
        reqs_by_id[r["id"]] = item

    ac_rows = conn.execute(text("""
        SELECT a.id, a.external_id, a.requirement_id, a.criterion, a.status, a.origin,
               r.external_id AS requirement, r.title AS requirement_title, r.priority
        FROM acceptance_criterion a
        JOIN requirement r ON r.id = a.requirement_id
        WHERE a.requirement_id = ANY(:req_ids)
        ORDER BY r.priority, r.external_id, a.external_id
    """), {"req_ids": req_ids}).mappings().all() if req_ids else []

    acs_by_id: dict[int, dict] = {}
    for row in ac_rows:
        ac = dict(row)
        ac["tests"] = []
        acs_by_id[ac["id"]] = ac
        reqs_by_id[ac["requirement_id"]]["acs"].append(ac)

    # Tests linked to the requirements in scope (plus orphan tests when viewing all releases).
    test_rows = conn.execute(text("""
        SELECT t.id, t.external_id, t.title, t.status, t.test_type, t.origin,
               l.external_id AS link, l.status AS link_status,
               l.requirement_id AS linked_req_id, l.acceptance_criterion_id AS linked_ac_id,
               r.external_id AS requirement, r.title AS requirement_title, r.priority,
               a.external_id AS ac,
               latest.external_id AS latest_run, latest.outcome AS latest_outcome,
               latest.release_ext AS latest_release, latest.executed_at AS latest_run_at
        FROM test_case t
        JOIN project p ON p.id = t.project_id AND p.key = :project
        LEFT JOIN trace_link l ON l.test_case_id = t.id
        LEFT JOIN requirement r ON r.id = COALESCE(l.requirement_id, t.requirement_id)
        LEFT JOIN acceptance_criterion a ON a.id = l.acceptance_criterion_id
        LEFT JOIN LATERAL (
            SELECT e.external_id, e.outcome, rel.external_id AS release_ext, e.executed_at
            FROM test_execution e
            JOIN release rel ON rel.id = e.release_id
            WHERE e.test_case_id = t.id
              AND (CAST(:release AS text) IS NULL OR rel.external_id = :release)
            ORDER BY e.executed_at DESC NULLS LAST, e.external_id DESC
            LIMIT 1
        ) latest ON true
        WHERE (CAST(:release AS text) IS NULL)
           OR l.requirement_id = ANY(:req_ids)
        ORDER BY t.external_id, l.external_id NULLS LAST
    """), {"project": project, "release": rel, "req_ids": req_ids}).mappings().all()

    defect_rows = conn.execute(text("""
        SELECT d.id, d.external_id, d.severity, d.status, d.summary,
               d.test_case_id, d.requirement_id,
               t.external_id AS test, r.external_id AS requirement, r.title AS requirement_title,
               rel.external_id AS logged_release
        FROM defect d
        JOIN project p ON p.id = d.project_id AND p.key = :project
        JOIN release rel ON rel.id = d.release_id
        LEFT JOIN test_case t ON t.id = d.test_case_id
        LEFT JOIN requirement r ON r.id = d.requirement_id
        WHERE CAST(:release AS text) IS NULL
           OR d.requirement_id = ANY(:req_ids)
        ORDER BY d.severity, d.status, d.external_id
    """), {"project": project, "release": rel, "req_ids": req_ids}).mappings().all()

    defects_by_test: dict[int, list[dict]] = defaultdict(list)
    defects_by_req: dict[int, list[dict]] = defaultdict(list)
    all_defects: list[dict] = []
    for drow in defect_rows:
        d = dict(drow)
        d["is_open"] = d["status"] in ("OPEN", "IN_PROGRESS")
        all_defects.append(d)
        if d["test_case_id"]:
            defects_by_test[d["test_case_id"]].append(d)
        if d["requirement_id"] and d["requirement_id"] in reqs_by_id:
            defects_by_req[d["requirement_id"]].append(d)

    unique_tests: dict[int, dict] = {}
    for trow in test_rows:
        t = dict(trow)
        t["defects"] = defects_by_test.get(t["id"], [])
        t["open_defects"] = [d for d in t["defects"] if d["is_open"]]
        t["is_active_link"] = t["status"] == "ACTIVE" and t["link_status"] == "ACTIVE"
        if t["id"] not in unique_tests:
            unique_tests[t["id"]] = {**t, "acs": [t["ac"]] if t["ac"] else [],
                                     "requirements": [t["requirement"]] if t["requirement"] else []}
        else:
            if t["ac"] and t["ac"] not in unique_tests[t["id"]]["acs"]:
                unique_tests[t["id"]]["acs"].append(t["ac"])
            if t["requirement"] and t["requirement"] not in unique_tests[t["id"]]["requirements"]:
                unique_tests[t["id"]]["requirements"].append(t["requirement"])

        if t["linked_ac_id"] and t["linked_ac_id"] in acs_by_id:
            acs_by_id[t["linked_ac_id"]]["tests"].append(t)
        elif t["linked_req_id"] and t["linked_req_id"] in reqs_by_id:
            reqs_by_id[t["linked_req_id"]]["direct_tests"].append(t)

    # Summarize coverage, execution and defect health per AC and per requirement.
    all_reqs: list[dict] = []
    all_acs: list[dict] = []
    labels = readiness_labels(conn, release, project) if release else {}
    for req in reqs_by_id.values():
        req["defects"] = defects_by_req.get(req["id"], [])
        open_defects = [d for d in req["defects"] if d["is_open"]]
        blocking_defects = [d for d in open_defects if d["severity"] in ("S1", "S2")]

        active_test_ids: set[int] = set()
        failed_test_ids: set[int] = set()
        not_run_test_ids: set[int] = set()

        for ac in req["acs"]:
            ac_active = [t for t in ac["tests"] if t["is_active_link"]]
            ac["active_tests"] = len({t["id"] for t in ac_active})
            ac["needs_tests"] = ac["status"] == "APPROVED" and ac["active_tests"] == 0
            all_acs.append(ac)
            for t in ac_active:
                active_test_ids.add(t["id"])
                if t["latest_outcome"] in ("FAIL", "BLOCKED"):
                    failed_test_ids.add(t["id"])
                elif t["latest_outcome"] is None or t["latest_outcome"] == "NOT_RUN":
                    not_run_test_ids.add(t["id"])

        for t in req["direct_tests"]:
            if t["is_active_link"]:
                active_test_ids.add(t["id"])
                if t["latest_outcome"] in ("FAIL", "BLOCKED"):
                    failed_test_ids.add(t["id"])
                elif t["latest_outcome"] is None or t["latest_outcome"] == "NOT_RUN":
                    not_run_test_ids.add(t["id"])

        req["ac_count"] = len(req["acs"])
        req["active_tests"] = len(active_test_ids)
        req["open_defects"] = len(open_defects)
        req["blocking_defects"] = len(blocking_defects)
        req["failed_runs"] = len(failed_test_ids)
        req["not_run"] = len(not_run_test_ids)

        # The label is the readiness rules' answer for this release (D9), never a second rule here.
        if release:
            req["health"], req["health_label"], req["health_variant"] = LABELS[labels.get(req["external_id"])]
        else:
            req["health"], req["health_label"], req["health_variant"] = None, "", ""
        all_reqs.append(req)

    return {
        "requirements": all_reqs,
        "acs": all_acs,
        "tests": list(unique_tests.values()),
        "defects": all_defects,
    }


def _matches_query(needle: str, *fields: str | None) -> bool:
    if not needle:
        return True
    return any(needle in (f or "").lower() for f in fields)


def _req_matches_query(req: dict, needle: str) -> bool:
    if not needle:
        return True
    if _matches_query(needle, req["external_id"], req["title"], req["description"], req["domain"]):
        return True
    for ac in req["acs"]:
        if _matches_query(needle, ac["external_id"], ac["criterion"]):
            return True
        for t in ac["tests"]:
            if _matches_query(needle, t["external_id"], t["title"]):
                return True
    return any(_matches_query(needle, d["external_id"], d["summary"]) for d in req["defects"])


def _req_matches_health(req: dict, health: str) -> bool:
    if health == "all":
        return True
    if health == "issues":
        return req["health"] in ("blocked", "attention")
    if health == "gaps":
        return req["active_tests"] == 0 or any(ac["needs_tests"] for ac in req["acs"])
    if health == "defects":
        return req["open_defects"] > 0
    if health in ("accepted", "healthy"):
        return req["health"] == health
    return True


def criteria_to_work_on(conn: Connection, project: str) -> dict:
    """For Home: criteria still in draft, and approved ones with no active test, in any release."""
    row = conn.execute(text("""
        SELECT
            (SELECT count(*) FROM acceptance_criterion a JOIN project p ON p.id = a.project_id
             WHERE p.key = :p AND a.status = 'DRAFT') AS draft_acs,
            (SELECT count(*) FROM acceptance_criterion a JOIN project p ON p.id = a.project_id
             WHERE p.key = :p AND a.status = 'APPROVED'
               AND NOT EXISTS (
                   SELECT 1 FROM trace_link l JOIN test_case t ON t.id = l.test_case_id
                   WHERE l.acceptance_criterion_id = a.id AND l.status = 'ACTIVE' AND t.status = 'ACTIVE'
               )) AS uncovered_acs
    """), {"p": project}).mappings().one()
    return dict(row)


@router.get("", response_class=HTMLResponse)
def explore_page(request: Request, view: str = "tree", release: str | None = None,
                 priority: str = "all", health: str = "all", q: str = "",
                 project: str = Depends(known_project), conn: Connection = Depends(db)):
    """Browse every requirement, AC, test and defect, connected in a tree or as flat tables."""
    valid_releases = [r[0] for r in conn.execute(text(
        "SELECT rel.external_id FROM release rel JOIN project p ON p.id = rel.project_id "
        "WHERE p.key = :project ORDER BY rel.external_id DESC"), {"project": project})]
    active_release = _norm_release(release, valid_releases, chosen_release(request, project))
    view = view if view in VIEWS else "tree"
    priority = priority if priority in PRIORITIES else "all"
    health = health if health in dict(HEALTH_OPTIONS) else "all"
    if not active_release and health in LABEL_FILTERS:
        health = "all"
    health_options = [o for o in HEALTH_OPTIONS if active_release or o[0] not in LABEL_FILTERS]
    needle = q.strip().lower()

    graph = load_explorer(conn, active_release, project)

    reqs = [r for r in graph["requirements"]
            if (priority == "all" or r["priority"] == priority)
            and _req_matches_health(r, health)
            and _req_matches_query(r, needle)]
    acs = [a for a in graph["acs"]
           if (priority == "all" or a["priority"] == priority)
           and (health != "gaps" or a["needs_tests"])
           and _matches_query(needle, a["external_id"], a["criterion"], a["requirement"], a["requirement_title"])]
    tests = [t for t in graph["tests"]
             if (priority == "all" or t["priority"] == priority)
             and (health != "defects" or t["open_defects"])
             and _matches_query(needle, t["external_id"], t["title"], t["requirement"], t["requirement_title"],
                                " ".join(t["acs"]))]
    defects = [d for d in graph["defects"]
               if (health != "defects" or d["is_open"])
               and _matches_query(needle, d["external_id"], d["summary"], d["test"],
                                  d["requirement"], d["requirement_title"])]

    def view_url(target_view: str) -> str:
        params = {"view": target_view, "release": active_release or "all"}
        if priority != "all":
            params["priority"] = priority
        if health != "all":
            params["health"] = health
        if q.strip():
            params["q"] = q.strip()
        return in_project("/traceability?", project) + urlencode(params)

    counts = {
        "requirements": len(reqs),
        "acs": len(acs),
        "tests": len(tests),
        "defects": len(defects),
    }

    return page(request, "explore.html", conn,
                active_view=view, view_url=view_url, active_release=active_release,
                priority=priority, health=health, q=q.strip(),
                priorities=PRIORITIES, health_options=health_options,
                reqs=reqs, acs=acs, tests=tests, defects=defects, counts=counts)
