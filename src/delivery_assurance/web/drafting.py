"""Draft ACs or tests from an AC's page (W8-06): a free preview, then one paid run.

The same functions as `uv run gen-ac` and `uv run gen-tests`. A run only writes DRAFTs: what becomes part of
the project is still decided on the review pages.

Paying twice by accident is prevented in three places:
  - a run that saved something redirects, so reloading its result sends nothing;
  - `seen` is the AC's latest run when the preview was drawn. If there is a newer one, the
    run is refused (the back button, or an old tab);
  - one run at a time per AC and kind (two tabs, or two quick clicks).
"""

import logging
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from delivery_assurance.ac_generation import Generation, Target, build_target_pack, load_target, run_one
from delivery_assurance.grounding import EvidencePack
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_queue import ac_rows, requirement_standing, test_rows
from delivery_assurance.test_evidence import build_test_pack, load_test_target
from delivery_assurance.test_generation import TestRun, run_tests
from delivery_assurance.web.core import PROJECT, chosen_release, db, engine, page, read_form, writer
from delivery_assurance.web.reasons import criteria_by_requirement

router = APIRouter(prefix="/draft")
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Kind:
    key: str          # in the address, and the review queue's Type filter
    noun: str
    table: str
    calls: str        # what a run pays for
    cost: float       # US dollars per run with the models of ADR 0007
    time: str


KINDS = {
    "ac": Kind("ac", "acceptance criteria", "ac_candidate",
               "one to write up to three drafts, one to judge them, one per draft to rate it",
               0.01, "about 30 seconds"),      # not measured on Haiku; $0.09 on Opus 5.5, 40x its price
    "test": Kind("test", "tests", "test_candidate", "one to write the tests, one to judge them",
                 0.04, "20 to 30 seconds"),    # 12 Sonnet 5.6 runs, 2026-12-22
}


def kind_of(kind: str) -> Kind:
    if kind not in KINDS:
        raise HTTPException(404, f"{kind} can't be drafted")
    return KINDS[kind]


@dataclass
class Job:
    """What one run would work from. Building it is free."""
    kind: Kind
    target: Target
    pack: EvidencePack | None  # None: not allowed, see `blocked`
    focus: str | None         # tests only: what to test, in the person's words
    blocked: str | None
    seen: int                 # the AC's latest run, 0 if none
    undecided: int            # drafts of that run still waiting, which a new run replaces


def prepare(conn: Connection, kind: Kind, ac: str, focus: str = "") -> Job:
    ensure_review_tables(conn)
    focus = " ".join(focus.split()) or None
    pack = blocked = None
    try:
        target = load_target(conn, ac, PROJECT)
        if kind.key == "test":
            target, domain = load_test_target(conn, ac, PROJECT)
            pack = build_test_pack(conn, target, domain, focus=focus)
        else:
            pack = build_target_pack(conn, target)
    except KeyError as e:
        raise HTTPException(404, f"unknown acceptance criterion {ac}") from e
    except ValueError as e:              # the rule lives in load_test_target: APPROVED ACs only
        blocked = str(e)
    rows = test_rows if kind.key == "test" else ac_rows
    return Job(kind, target, pack, focus, blocked, latest_run(conn, kind, ac), len(rows(conn, ac=ac, project=PROJECT)))


def latest_run(conn: Connection, kind: Kind, ac: str) -> int:
    return conn.execute(text(
        f"SELECT coalesce(max(grounded_output_id), 0) FROM {kind.table} "
        "WHERE project = :project AND source_ac = :ac AND status <> 'EVAL'"),
        {"project": PROJECT, "ac": ac}).scalar_one()


def run(job: Job) -> Generation | TestRun:
    """The paid part. It records its own calls and drafts."""
    if job.kind.key == "test":
        return run_tests(job.target, job.pack, focus=job.focus, engine=engine())
    return run_one(job.target, job.pack, engine=engine())


class Refused(Exception):
    """Nothing was run and nothing was paid."""


running: set[tuple[str, str]] = set()
running_lock = Lock()


@contextmanager
def only_run(kind: Kind, ac: str) -> Iterator[None]:
    key = (kind.key, ac)
    with running_lock:
        if key in running:
            raise Refused(f"A run for {ac} is already going. Its drafts will appear in the review queue.")
        running.add(key)
    try:
        yield
    finally:
        with running_lock:
            running.discard(key)


@router.get("", response_class=HTMLResponse)
def hub(request: Request, release: str | None = None, q: str = "", conn: Connection = Depends(db)):
    """Starting point for drafting: approved ACs missing a test, draft ACs to rewrite, and a picker."""
    ensure_review_tables(conn)
    valid_releases = [r[0] for r in conn.execute(text(
        "SELECT rel.external_id FROM release rel JOIN project p ON p.id = rel.project_id "
        "WHERE p.key = :project ORDER BY rel.external_id DESC"), {"project": PROJECT})]
    if release == "all":
        active_release = ""
    elif release in valid_releases:
        active_release = release
    else:
        fallback = chosen_release(request)
        active_release = fallback if (release is None and fallback in valid_releases) else ""

    rel = active_release or None
    rows = conn.execute(text("""
        SELECT a.external_id AS ac, a.criterion, a.status,
               r.external_id AS requirement, r.title AS requirement_title, r.priority,
               count(DISTINCT t.id) FILTER (WHERE t.status = 'ACTIVE' AND l.status = 'ACTIVE') AS active_tests
        FROM acceptance_criterion a
        JOIN requirement r ON r.id = a.requirement_id
        JOIN project p ON p.id = r.project_id AND p.key = :project
        LEFT JOIN trace_link l ON l.acceptance_criterion_id = a.id
        LEFT JOIN test_case t ON t.id = l.test_case_id
        WHERE CAST(:release AS text) IS NULL
           OR EXISTS (
               SELECT 1 FROM release_scope rs2
               JOIN release rel2 ON rel2.id = rs2.release_id
               WHERE rs2.requirement_id = r.id AND rs2.in_scope AND rel2.external_id = :release
           )
        GROUP BY a.id, r.id
        ORDER BY r.priority, r.external_id, a.external_id
    """), {"project": PROJECT, "release": rel}).mappings().all()

    needle = q.strip().lower()
    all_acs = [row for row in rows if not needle or any(
        needle in (row[k] or "").lower() for k in ("ac", "criterion", "requirement", "requirement_title"))]
    standing = requirement_standing(conn, PROJECT)

    def job(kind: str, acs: list) -> dict:
        """Its criteria by requirement: first those that keep a release blocked, then the rest."""
        groups = [g | {"blocks": standing[g["requirement"]]["blocks"]}
                  for g in criteria_by_requirement(conn, acs, kind, PROJECT)]
        return {"total": len(acs), "cost": KINDS[kind].cost, "first": [g for g in groups if g["blocks"]],
                "rest": [g for g in groups if not g["blocks"]]}

    return page(request, "draft_hub.html", conn, active_release=active_release, q=q.strip(), all_acs=all_acs,
                clarify=job("ac", [a for a in all_acs if a["status"] == "DRAFT"]),
                tests=job("test", [a for a in all_acs if a["status"] == "APPROVED" and not a["active_tests"]]))


@router.get("/go")
def go(kind: str = "test", ac: str = ""):
    """Jump from the 'Draft from any criterion' picker straight to its free preview page."""
    k = kind_of(kind)
    ac = ac.strip()
    if not ac:
        return RedirectResponse("/draft", status_code=303)
    return RedirectResponse(f"/draft/{k.key}/{ac}", status_code=303)


@router.get("/{kind}/{ac}", response_class=HTMLResponse)
def preview(request: Request, ac: str, kind: Kind = Depends(kind_of), focus: str = "",
            failed: int | None = None, conn: Connection = Depends(db)):
    """Free: the evidence a run would use, what it costs, and the drafts it would replace."""
    error = conn.execute(text("SELECT error FROM grounded_output WHERE id = :id"),
                         {"id": failed}).scalar() if failed else None
    return page(request, "draft.html", conn, job=prepare(conn, kind, ac, focus), failed=error)


@router.post("/{kind}/{ac}", response_class=HTMLResponse)
def draft(request: Request, ac: str, kind: Kind = Depends(kind_of), form: dict = Depends(read_form),
          begin=Depends(writer)):
    """Paid: write the drafts, then open them in the review queue."""
    refused = failed = None
    focus = form.get("focus", "")
    try:
        with only_run(kind, ac):
            with begin() as conn:        # closed before the slow part
                job = prepare(conn, kind, ac, focus)
            if job.blocked:
                raise Refused(job.blocked)
            if form.get("seen") != str(job.seen):
                raise Refused(f"{ac} has had a new run since you opened this page, so nothing was run. "
                              "This page now shows the latest state.")
            result = run(job)
        if result.draft is None:         # refused or malformed: paid for and recorded, but no drafts
            query = urlencode({"focus": focus, "failed": result.output_id})
            return RedirectResponse(f"/draft/{kind.key}/{ac}?{query}", status_code=303)
        query = urlencode({"type": kind.key, "ac": ac, "drafted": result.output_id})
        return RedirectResponse(f"/review?{query}", status_code=303)
    except HTTPException:                # an unknown AC
        raise
    except Refused as e:
        refused = str(e)
    except Exception as e:               # no key, no network, rate limit: only the adapter knows the types
        log.exception("drafting from %s failed", ac)
        failed = f"{type(e).__name__}: {e}"
    with begin() as conn:
        response = page(request, "draft.html", conn, job=prepare(conn, kind, ac, focus),
                        refused=refused, failed=failed)
    response.status_code = 409 if refused else 502
    return response


def run_summary(conn: Connection, output_id: int | None) -> dict | None:
    """What a finished run made and cost, for the review queue it leads to."""
    out = conn.execute(text("""
        SELECT id, answer_call_id, judge_call_id, error FROM grounded_output WHERE id = :id"""),
        {"id": output_id}).mappings().one_or_none() if output_id else None
    if out is None:
        return None
    for kind in KINDS.values():
        rated = "classifier_call_id" if kind.key == "ac" else "NULL::integer"
        rows = conn.execute(text(f"SELECT source_ac, check_status, {rated} AS call FROM {kind.table} "
                                 "WHERE grounded_output_id = :id"), {"id": output_id}).all()
        if rows:
            calls = {out["answer_call_id"], out["judge_call_id"], *(r.call for r in rows)} - {None}
            cost = conn.execute(text("SELECT sum(cost_usd) FROM llm_call WHERE id = ANY(:ids)"),
                                {"ids": list(calls)}).scalar()
            return {"ac": rows[0].source_ac, "kind": kind, "drafts": len(rows), "error": out["error"],
                    "checks": Counter(r.check_status for r in rows), "cost": cost}
    return None
