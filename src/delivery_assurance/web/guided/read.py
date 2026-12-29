"""Guided pages that explain (W8-17): the trail behind a criterion, a change, an answer and what AI
may do. Every line is read from a stored record or a saved result; nothing here is typed in.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from delivery_assurance import ac_labels
from delivery_assurance.ai_quality import quality
from delivery_assurance.change_impact import doc07_citations, impact
from delivery_assurance.grounding import build_pack
from delivery_assurance.review_queue import decisions, item_ref
from delivery_assurance.test_evidence import resolve
from delivery_assurance.traceability import requirement_evidence
from delivery_assurance.web import ask, drafting, items, reviews
from delivery_assurance.web.changes import stale_rows, steps
from delivery_assurance.web.core import DRAFTING, PROJECT, db, engine, in_project, known_project, read_form
from delivery_assurance.web.guided.shell import PREFIX, address, known_release, reference_only, show
from delivery_assurance.web.quality import by_who

router = APIRouter()


# --- Trail: one criterion, from its first wording to its tests ----------------------

def approvals(conn: Connection, project: str) -> dict[str, dict]:
    """Approved item ID -> its decision."""
    return {d["external_id"]: d for d in decisions(conn, project=project)
            if d["action"] == "APPROVE" and d["external_id"]}


def trail_of(conn: Connection, ac: str, project: str) -> dict:
    """The stored steps behind a criterion. A rewrite starts from the wording it replaced."""
    approved = approvals(conn, project)
    decision = approved.get(ac)
    if decision and not decision["candidate_id"]:      # an approved test, not a criterion
        raise HTTPException(404, f"unknown acceptance criterion {ac}")
    draft = conn.execute(text("""
        SELECT c.*, g.created_at AS written_at FROM ac_candidate c JOIN grounded_output g ON g.id = c.grounded_output_id
        WHERE c.id = :id"""), {"id": decision["candidate_id"]}).mappings().one() if decision else None
    first = draft["source_ac"] if draft else ac
    rows = {r["external_id"]: r for r in conn.execute(text("""
        SELECT a.external_id, a.criterion, a.status, a.origin, r.external_id AS requirement, r.title,
               r.title || ': ' || coalesce(r.description, '') AS req_text
        FROM acceptance_criterion a JOIN requirement r ON r.id = a.requirement_id
        JOIN project p ON p.id = r.project_id AND p.key = :project
        WHERE a.external_id = ANY(:ids)"""), {"project": project, "ids": [ac, first]}).mappings()}
    if ac not in rows:
        raise HTTPException(404, f"unknown acceptance criterion {ac}")
    original = rows.get(first)
    label = None
    if original:
        found = ac_labels.Criterion(first, original["requirement"], "", original["criterion"], original["req_text"])
        label = ac_labels.saved(conn, [found.input_hash]).get(found.input_hash)
    edits = [d for d in decisions(conn, ("ac", draft["id"])) if d["action"] == "EDIT"][::-1] if draft else []
    tests = [{**t, "ref": item_ref("test", t["id"]), "decision": next(
        (d for d in approved.values() if d["test_candidate_id"] == t["id"]), None)}
        for t in conn.execute(text("""
            SELECT c.id, c.title, c.status, g.created_at AS written_at
            FROM test_candidate c JOIN grounded_output g ON g.id = c.grounded_output_id
            WHERE c.project = :project AND c.source_ac = :ac AND c.status <> 'EVAL'
              AND (c.status = 'APPROVED' OR c.grounded_output_id = (
                   SELECT max(x.grounded_output_id) FROM test_candidate x
                   WHERE x.project = c.project AND x.source_ac = c.source_ac AND x.status <> 'EVAL'))
            ORDER BY c.id"""), {"project": project, "ac": ac}).mappings()]
    now = rows[ac]
    linked = conn.execute(text("""
        SELECT t.external_id AS id, t.title, t.status, t.origin, bool_or(l.status = 'ACTIVE') AS linked
        FROM trace_link l
        JOIN test_case t ON t.id = l.test_case_id JOIN acceptance_criterion a ON a.id = l.acceptance_criterion_id
        JOIN project p ON p.id = a.project_id AND p.key = :project WHERE a.external_id = :ac
        GROUP BY t.id ORDER BY 1"""), {"project": project, "ac": ac}).mappings().all()
    # Coverage's own rule (uncovered.sql): an active test on an active link. Any other proves nothing here.
    covering = [t["id"] for t in linked if t["status"] == "ACTIVE" and t["linked"]]
    ran = {r["test"]: r for r in requirement_evidence(conn, now["requirement"], project)}
    outcomes = {ran.get(t, {}).get("latest_outcome") for t in covering}
    out_of_date = bool(set(covering) & {s["test"] for s in impact(conn, project=project).stale})
    # Approved rewrites of this wording, which have trails of their own.
    rewrites = [{"id": i, "text": words} for i, words in conn.execute(text("""
        SELECT a.external_id, a.criterion FROM acceptance_criterion a
        JOIN project p ON p.id = a.project_id AND p.key = :project
        WHERE a.external_id = ANY(:ids) AND a.external_id <> :ac ORDER BY 1"""), {"project": project, "ac": ac, "ids": [
            i for i, d in approved.items() if d["candidate_id"] and i.startswith(f"{ac}-G")]})]
    return {"ac": ac, "now": now, "first": first, "original": original, "rated": label, "draft": draft,
            "edits": edits, "decision": decision, "drafted": tests, "rewrites": rewrites,
            "passages": resolve(conn, project, draft["cited_chunk_ids"]) if draft else {},
            "linked": [t for t in linked if t["origin"] == "HUMAN"],
            "runs": {t: ran[t] for t in covering if t in ran}, "has_test": bool(covering),
            "proven": "PASS" in outcomes and not outcomes & {"FAIL", "BLOCKED"} and not out_of_date,
            "failed": "FAIL" in outcomes, "blocked": "BLOCKED" in outcomes, "out_of_date": out_of_date}


@router.get(PREFIX + "/trail/{ac}", response_class=HTMLResponse)
def trail(request: Request, release: str, ac: str, project: str = Depends(known_project),
          conn: Connection = Depends(db)):
    """Every step a criterion took, and who took it."""
    return show(request, "trail", conn, release, records=in_project(f"/items/{ac}", project),
                **trail_of(conn, ac, project))


# --- Change: a rule moved ------------------------------------------------------------

@router.get(PREFIX + "/changes", response_class=HTMLResponse)
def changes(request: Request, release: str, project: str = Depends(known_project), conn: Connection = Depends(db)):
    found = impact(conn, project=project)
    newest = sorted(found.changes, key=lambda c: (str(c.requested or ""), c.id), reverse=True)
    stale = stale_rows(found.stale)
    return show(request, "changes", conn, release, records=in_project("/changes", project), changes=[
        {"change": c, "stale": len({s["test"] for s in stale if s["requirement"] in c.requirements})} for c in newest])


@router.get(PREFIX + "/changes/{change}", response_class=HTMLResponse)
def change(request: Request, release: str, change: str, project: str = Depends(known_project),
           conn: Connection = Depends(db)):
    """One change: the rule now, the criteria it reaches and the tests that no longer prove it."""
    found = impact(conn, project=project)
    c = next((x for x in found.changes if x.id == change), None)
    if c is None:
        raise HTTPException(404, f"unknown change {change}")
    stale: dict[str, dict] = {}
    for row in stale_rows(found.stale):
        if row["requirement"] in c.requirements:
            stale.setdefault(row["test"], row)
    requirements = conn.execute(text("""
        SELECT r.external_id AS id, r.title, r.description, r.version, r.effective_date FROM requirement r
        JOIN project p ON p.id = r.project_id AND p.key = :project WHERE r.external_id = ANY(:ids) ORDER BY 1"""),
        {"project": project, "ids": c.requirements}).mappings().all()
    # Each criterion the change reaches with its tests. A stale test's criterion is what it still proves.
    tests: dict[str, list[str]] = {}
    for item in (i for i in c.items if i["item_type"] == "AC" and i["scope"] == "DIRECT"):
        tests[item["item_id"]] = []
    for ac, test in conn.execute(text("""
        SELECT DISTINCT a.external_id, t.external_id FROM trace_link l
        JOIN acceptance_criterion a ON a.id = l.acceptance_criterion_id JOIN test_case t ON t.id = l.test_case_id
        JOIN project p ON p.id = a.project_id AND p.key = :project WHERE a.external_id = ANY(:acs) ORDER BY 1, 2"""),
            {"project": project, "acs": list(tests)}):
        tests[ac].append(test)
    drafts: dict[str, list] = {}
    for d in reviews.waiting(conn, project) if project in DRAFTING else ():
        if d.kind == "test":
            drafts.setdefault(d.state.source_ac, []).append(d)
    status = {i["item_id"]: i["item_status"] for i in c.items if i["item_type"] == "AC"}
    return show(request, "change", conn, release, records=in_project(f"/changes/{change}", project), change=c,
                requirements=requirements, stale=list(stale.values()), todo=steps(c),
                words=items.titles(conn, [*tests, *stale], project),
                drafts=drafts,
                proves=[ac for ac, of in tests.items() if set(of) & set(stale)],
                untested=[ac for ac, of in tests.items() if not of and status[ac] == "APPROVED"],
                cites=doc07_citations(conn, c.type, c.description), cost=drafting.KINDS["test"].cost)


# --- Answer ----------------------------------------------------------------------------

@router.get(PREFIX + "/ask", response_class=HTMLResponse)
def question(request: Request, release: str, q: str = "", project: str = Depends(reference_only),
             conn: Connection = Depends(db)):
    """Free. A question that names a record gets links to it; one about a policy gets the passages found."""
    q = q.strip()
    if not q:
        return RedirectResponse(address(project, release))
    return show(request, "answer", conn, release, records=f"/ask?{ask.query(q)}", q=q, grounded=None,
                named=items.named_in(conn, q, project), pack=build_pack(conn, q))


@router.post(PREFIX + "/ask", response_class=HTMLResponse, dependencies=[Depends(known_release)])
def answer(request: Request, release: str, form: dict = Depends(read_form), project: str = Depends(reference_only)):
    """Paid. The same steps as the Ask page: answer from the passages, check citations, judge each claim."""
    q = form.get("q", "").strip()
    if not q:
        raise HTTPException(400, "Enter a question.")
    grounded = ask.answer_question(q)
    with engine().connect() as conn:
        return show(request, "answer", conn, release, records=f"/ask?{ask.query(q)}", q=q, grounded=grounded,
                    named=items.named_in(conn, q, project), pack=grounded.pack, reading=ask.reading(grounded),
                    verdicts={v.claim: v for v in grounded.verdicts}, cost=ask.cost_of(grounded))


# --- Trust -------------------------------------------------------------------------------

@router.get(PREFIX + "/trust", response_class=HTMLResponse)
def trust(request: Request, release: str, project: str = Depends(known_project), conn: Connection = Depends(db)):
    """What AI may do, and how often it was right in the newest saved evaluation."""
    q = quality(conn)
    ran = datetime.fromisoformat(q["score"]["finished_at"]) if q["score"] else None
    return show(request, "trust", conn, release, records="/quality", q=q, split=by_who(q), ran=ran,
                missed=[s for s in q["scenarios"] if s["cost_usd"] and not s["passed"]])
