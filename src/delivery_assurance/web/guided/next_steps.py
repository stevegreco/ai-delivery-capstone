"""Which decision comes next on a release (W8-17). Fixed rules, no AI.

The readiness rules say what is wrong. This only sorts it: what a person can clear in the app, in
which order, and what needs a team. Order, decided by Steve on 2026-12-29: what blocks the release
first, then the cheapest step (drafts that wait, then a criterion ready for a test, then a criterion
too vague to test), then priority.
"""

from dataclasses import dataclass, field, replace

from sqlalchemy import Connection

from delivery_assurance import ac_labels
from delivery_assurance.readiness import Readiness
from delivery_assurance.review_queue import ac_rows, test_rows
from delivery_assurance.risk_acceptance import ACCEPTABLE_RULES
from delivery_assurance.web import items, reasons
from delivery_assurance.web.core import PROJECT
from delivery_assurance.web.drafting import KINDS
from delivery_assurance.web.reviews import Draft, load_draft

CHECK_TEST, CHECK_AC, DRAFT_TEST, REWRITE = ORDER = ("CHECK_TEST", "CHECK_AC", "DRAFT_TEST", "REWRITE")
DRAFTS = {DRAFT_TEST: "test", REWRITE: "ac"}      # the paid steps -> what a run writes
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
    criterion: str = ""
    unclear: list[str] = field(default_factory=list)    # why AI rated that criterion unclear
    others: int = 0                                     # other criteria it could have used
    tests: list[str] = field(default_factory=list)      # tests people wrote that aren't active
    rejected: bool = False                              # its last drafts were all decided, none approved
    clearest: bool = False                              # AI rated its criteria, and none is clearer than this one
    risk: str = ""                                      # the rule, where a person may accept the gap as a risk

    @property
    def cost(self) -> float:
        return KINDS[DRAFTS[self.kind]].cost if self.kind in DRAFTS else 0

    @property
    def writes(self) -> str:
        return DRAFTS.get(self.kind, "")

    @property
    def hopeless(self) -> bool:
        """Drafts wait, but the rules let nobody approve any of them."""
        return bool(self.drafts) and all(d.verdict == "reject" for d in self.drafts)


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

    @property
    def acceptable(self) -> int:
        return sum(can_accept(reason) for reason, _ in self.teams)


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
    if project != PROJECT:                    # drafting and review read the reference project only
        return []
    reqs = [g["requirement"] for g in gaps]
    work, titles = reasons.gap_work(conn, reqs, project), items.titles(conn, reqs, project)
    criteria = [c for c in ac_labels.in_scope(conn, release, project) if c.requirement in work]
    saved = ac_labels.saved(conn, [c.input_hash for c in criteria])
    labels = {c.ac: saved.get(c.input_hash) for c in criteria}
    words = {c.ac: c.ac_text for c in criteria}
    turned_down = {kind: {r["source_ac"] for r in rows(conn, "REJECTED", project=project)}
                   - {r["source_ac"] for r in rows(conn, "APPROVED", project=project)}
                   for kind, rows in (("test", test_rows), ("ac", ac_rows))}

    def clearest(acs: list[str], kind: str) -> dict:
        """Which criterion to work from: one whose drafts weren't turned down, then the clearest."""
        def rank(ac: str) -> int:
            label = (labels.get(ac) or {}).get("label")
            return CLARITY.index(label) if label in CLARITY else len(CLARITY)
        ac = min(acs, key=lambda ac: (ac in turned_down[kind], rank(ac), ac))
        label = labels.get(ac)
        return {"ac": ac, "criterion": words.get(ac, ""), "others": len(acs) - 1,
                "rejected": ac in turned_down[kind],
                "clearest": rank(ac) < len(CLARITY) and rank(ac) == min(map(rank, acs)),
                "unclear": label["reasons"] if label and label["label"] != "TESTABLE" else []}

    def to_check(refs: list[str]) -> list[Draft]:
        return sorted((load_draft(conn, r) for r in refs), key=lambda d: READY_FIRST.index(d.verdict))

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
                          impact=gap["impact"], risk=gap["rule"] if can_accept(gap) else "", tests=[t["id"] for t in w.tests], **step))
    return found


def can_accept(reason: dict) -> bool:
    """Whether a person may accept this risk. The rule itself is risk_acceptance.record's."""
    return reason["rule"] in ACCEPTABLE_RULES and reason["impact"] == "BLOCKED"


AI, YOU = "AI", "You"


@dataclass(frozen=True)
class PlanStep:
    who: str               # AI (paid) or You
    what: str
    kind: str              # the Step.kind it is, when its turn comes
    cost: float = 0


def path_of(step: Step) -> list[PlanStep]:
    """Every step from here until the requirement has an active test. The order never changes, so a
    plan is only where in it a requirement stands (decided by Steve on 2026-12-29: fixed rules)."""
    n = len(step.drafts)
    which = "the clearest criterion" if step.clearest else "a criterion" if step.others else "the criterion"
    whole = [PlanStep(AI, f"Rewrites {which} so that it can be tested", REWRITE, KINDS["ac"].cost),
             PlanStep(YOU, f"Check the {n} clearer criteria" if n > 1 else "Check the new wording and approve one",
                      CHECK_AC),
             PlanStep(AI, "Drafts tests from the approved criterion", DRAFT_TEST, KINDS["test"].cost),
             PlanStep(YOU, f"Check the {n} tests and approve one" if n > 1 and step.kind == CHECK_TEST
                      else "Check the tests and approve one", CHECK_TEST)]
    at = [p.kind for p in whole].index(step.kind)
    if step.hopeless:        # turn them down, then pay for new ones: the AI step just before
        return [PlanStep(YOU, f"Reject the {n} drafts, because none can be approved" if n > 1
                         else "Reject the draft, because it can’t be approved", step.kind),
                whole[at - 1], replace(whole[at], what="Check the new drafts and approve one"), *whole[at + 1:]]
    return whole[at:]
