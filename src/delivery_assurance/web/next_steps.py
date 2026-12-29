"""Which decision comes next on a release (W8-17). Fixed rules, no AI.

The readiness rules say what is wrong. This only sorts it: what a person can clear in the app, in
which order, and what needs a team. Order, decided by Steve on 2026-12-29: what blocks the release
first, then the cheapest step (drafts that wait, then a criterion ready for a test, then a criterion
too vague to test), then priority.
"""

from dataclasses import dataclass, field

from sqlalchemy import Connection

from delivery_assurance import ac_labels
from delivery_assurance.readiness import Readiness
from delivery_assurance.review_queue import ac_rows, test_rows
from delivery_assurance.web import items, reasons
from delivery_assurance.web.core import DRAFTING
from delivery_assurance.web.reviews import Draft, load_draft

CHECK_TEST, CHECK_AC, DRAFT_TEST, REWRITE = ORDER = ("CHECK_TEST", "CHECK_AC", "DRAFT_TEST", "REWRITE")
CLARITY = ("TESTABLE", "AMBIGUOUS", "INCOMPLETE")  # clearest first; anything else, or no label, is last
READY_FIRST = ("ready", "fix", "reject")


@dataclass
class Step:
    """The next thing a person can do about one requirement with no active test."""
    kind: str
    requirement: str
    title: str
    priority: str
    impact: str
    drafts: list[Draft] = field(default_factory=list)   # CHECK_*: the ones to check, ready ones first
    ac: str = ""                                        # DRAFT_TEST, REWRITE: the criterion to work from
    clearest: bool = False                              # AI rated its criteria, and none is clearer than this one


@dataclass
class Work:
    """Everything a release's reasons ask for, sorted by who can do it."""
    mine: list[Step]                 # in order
    teams: list[tuple[dict, reasons.Row]]      # blocking, and nobody can clear it here
    review: dict[str, list[reasons.Row]]       # needs a look, by rule; mine's gaps left out
    accepted: list[tuple[dict, reasons.Row]]
    blocked: int                     # how many reasons block

    @property
    def blocking(self) -> list[Step]:
        return [s for s in self.mine if s.impact == "BLOCKED"]


def find_work(conn: Connection, result: Readiness, project: str) -> Work:
    rows = reasons.reason_rows(conn, result.release, result.reasons, project)
    used: dict[str, int] = {}
    mine, teams, review, accepted = [], [], {}, []
    gaps = [r for r in result.reasons if r["rule"].startswith("UNCOVERED") and r["impact"] != "ACCEPTED_RISK"]
    steps = {s.requirement: s for s in gap_steps(conn, result.release, gaps, project)}
    for reason in result.reasons:
        rule = reason["rule"]
        at = used[rule] = used.get(rule, -1) + 1
        row = rows[rule][at]                  # reason_rows keeps the order within a rule
        if reason in gaps and reason["requirement"] in steps:
            mine.append(steps[reason["requirement"]])
        elif reason["impact"] == "BLOCKED":
            teams.append((reason, row))
        elif reason["impact"] == "REVIEW_REQUIRED":
            review.setdefault(rule, []).append(row)
        elif reason["impact"] == "ACCEPTED_RISK":
            accepted.append((reason, row))
    mine.sort(key=lambda s: (s.impact != "BLOCKED", ORDER.index(s.kind), s.priority, s.requirement))
    return Work(mine, teams, review, accepted, sum(r["impact"] == "BLOCKED" for r in result.reasons))


def gap_steps(conn: Connection, release: str, gaps: list[dict], project: str) -> list[Step]:
    """One step for each gap that can be worked on here. A gap with no criteria has none: its
    owner has to say what the requirement means first."""
    if project not in DRAFTING:
        return []
    reqs = [g["requirement"] for g in gaps]
    work, titles = reasons.gap_work(conn, reqs, project), items.titles(conn, reqs, project)
    criteria = [c for c in ac_labels.in_scope(conn, release, project) if c.requirement in work]
    saved = ac_labels.saved(conn, [c.input_hash for c in criteria])
    labels = {c.ac: saved.get(c.input_hash) for c in criteria}
    turned_down = {kind: {r["source_ac"] for r in rows(conn, "REJECTED", project=project)}
                   - {r["source_ac"] for r in rows(conn, "APPROVED", project=project)}
                   for kind, rows in (("test", test_rows), ("ac", ac_rows))}

    def clearest(acs: list[str], kind: str) -> dict:
        """Which criterion to work from: one whose drafts weren't turned down, then the clearest."""
        def rank(ac: str) -> int:
            label = (labels.get(ac) or {}).get("label")
            return CLARITY.index(label) if label in CLARITY else len(CLARITY)
        ac = min(acs, key=lambda ac: (ac in turned_down[kind], rank(ac), ac))
        return {"ac": ac, "clearest": rank(ac) < len(CLARITY) and rank(ac) == min(map(rank, acs))}

    def to_check(refs: list[str]) -> list[Draft]:
        return sorted((load_draft(conn, r, project) for r in refs), key=lambda d: READY_FIRST.index(d.verdict))

    found = []
    for gap in gaps:
        req = gap["requirement"]
        w = work[req]
        if w.test_drafts:
            step = {"kind": CHECK_TEST, "drafts": to_check(w.test_drafts)}
        elif w.approved:
            step = {"kind": DRAFT_TEST, **clearest(w.approved, "test")}
        elif w.ac_drafts:
            step = {"kind": CHECK_AC, "drafts": to_check(w.ac_drafts)}
        elif w.criteria:
            step = {"kind": REWRITE, **clearest([c["id"] for c in w.criteria], "ac")}
        else:
            continue
        found.append(Step(requirement=req, title=titles.get(req, req), priority=gap["priority"],
                          impact=gap["impact"], **step))
    return found
