"""Changes (W8-09): what each requirement change reaches, and what to do about it.

Display only. change_impact.impact gives the same rows as `uv run change-impact`; this groups
one change's rows by what a person does with them.
"""

from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import Connection

from delivery_assurance.change_impact import ACTION_ORDER, TYPE_WORDS, Change, doc07_citations, impact
from delivery_assurance.web import items
from delivery_assurance.web.core import db, known_project, page

router = APIRouter(prefix="/p/{project}/changes")

STATUSES = ("APPROVED", "IMPLEMENTING", "PROPOSED")   # the order the list shows them in
POSSIBLE = "POSSIBLE"
# What a person does, by action. Items that only share the changed requirement's domain (scope
# POSSIBLE) are shown apart, because they may not be affected at all.
STEPS = {"NEW_TEST_REQUIRED": "Write a new test", "REGENERATE": "Rewrite", "REVALIDATE": "Check again",
         POSSIBLE: "Maybe affected", "NO_ACTION": "Nothing to do"}
WHY = {
    ("NEW_TEST_REQUIRED", "RULE_CHANGE"): "The new rule needs a test of its own.",
    ("NEW_TEST_REQUIRED", "SECURITY_CHANGE"): "The stronger check needs a test of its own.",
    ("NEW_TEST_REQUIRED", "SCOPE_CHANGE"): "The wider scope needs a test of its own.",
    ("REGENERATE", "RULE_CHANGE"): "They may still describe the old rule.",
    ("REGENERATE", "API_CHANGE"): "They may still use the old contract.",
    ("REGENERATE", "SCOPE_CHANGE"): "They may leave out the wider scope.",
    ("REVALIDATE", "NFR_CHANGE"): "The target changed, so check them against the new one.",
    "REVALIDATE": "Linked to the requirement. They may still be right.",
    POSSIBLE: "Only in the same area of the product, so look at these last.",
    "NO_ACTION": "Listed so nothing the change reaches is left out.",
}
KINDS = {"REQUIREMENT": ("requirement", "requirements"), "AC": ("criterion", "criteria"),
         "TEST": ("test", "tests"), "STORY": ("story", "stories"), "DEFECT": ("defect", "defects"),
         "ENDPOINT": ("endpoint", "endpoints")}


@dataclass
class Step:
    name: str
    why: str
    count: str           # "3 criteria, 2 tests"
    items: list[dict]


def steps(change: Change) -> list[Step]:
    """A change's items by what to do, most work first."""
    found = []
    for key, name in STEPS.items():
        rows = [r for r in change.items if key == (POSSIBLE if r["scope"] == POSSIBLE else r["action"])]
        if not rows:
            continue
        numbers = [(sum(r["item_type"] == kind for r in rows), words) for kind, words in KINDS.items()]
        found.append(Step(name, WHY.get((key, change.type)) or WHY.get(key, ""),
                          ", ".join(f"{n} {words[n != 1]}" for n, words in numbers if n), rows))
    return found


def stale_rows(rows: list[dict]) -> list[dict]:
    """stale_tests rows with the reason in plain words. A row that can't be dated keeps the
    query's own words, which say what is missing."""
    def why(r: dict) -> str:
        if r["rule"] == "STALE_UNDATED":
            return r["detail"]
        days = (r["since"] - r["last_pass"]).days
        event = (f"{r['evidence'][3]} was requested" if r["rule"] == "STALE_CHANGE"
                 else f"the current version of {r['requirement']} took effect")
        return f"Last passed on {r['last_pass']}, {days} day{'' if days == 1 else 's'} before {event}."
    return [{**r, "why": why(r), "run": r["evidence"][1]} for r in rows]


@router.get("", response_class=HTMLResponse)
def change_list(request: Request, project: str = Depends(known_project), conn: Connection = Depends(db)):
    """Every change, with the newest agreed one open."""
    return changes_page(request, conn, project)


@router.get("/{change}", response_class=HTMLResponse)
def change_page(request: Request, change: str, project: str = Depends(known_project),
                conn: Connection = Depends(db)):
    """Every change, with this one open."""
    return changes_page(request, conn, project, change)


def changes_page(request: Request, conn: Connection, project: str, chosen: str | None = None) -> HTMLResponse:
    found = impact(conn, project=project)
    order = [*STATUSES, *sorted(found.statuses.keys() - set(STATUSES))]
    newest = sorted(found.changes, key=lambda c: (str(c.requested or ""), c.id), reverse=True)
    groups = [(s, [c for c in newest if c.status == s]) for s in order if found.statuses[s]]
    listed = [c for _, group in groups for c in group]
    change = next((c for c in listed if c.id == chosen), None) if chosen else next(iter(listed), None)
    if chosen and change is None:
        raise HTTPException(404, f"unknown change {chosen}")
    stale = stale_rows(found.stale)
    context = {}
    if change:
        context = {"steps": steps(change), "cites": doc07_citations(conn, change.type, change.description),
                   "stale": [s for s in stale if s["requirement"] in change.requirements],
                   "work": any(r["action"] in ("NEW_TEST_REQUIRED", "REGENERATE") for r in change.items)}
    return page(request, "changes.html", conn, found=found, groups=groups, change=change,
                totals=[(a, found.actions[a]) for a in ACTION_ORDER], all_stale=stale, types=TYPE_WORDS,
                conflicts=found.conflicts,
                titles=items.titles(conn, [r for c in found.changes for r in c.requirements], project), **context)
