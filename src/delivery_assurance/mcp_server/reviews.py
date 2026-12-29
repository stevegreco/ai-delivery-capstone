"""The review queue, one AI draft with its sources, and the decision a person makes on it.

What may be approved, and what needs a note, comes from the same functions as the web app's pages.
Reference project only, like those pages."""

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException
from mcp.server.apps import Apps
from mcp.server.mcpserver import Context
from sqlalchemy import Connection, text

from delivery_assurance.mcp_server import core
from delivery_assurance.mcp_server.core import CLIENT, REFERENCE, Refused, app_url, decision_tool, reply, view_tool
from delivery_assurance.review import ReviewError
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_queue import decisions, parse_item
from delivery_assurance.web import reviews
from delivery_assurance.web.core import label
from delivery_assurance.web.reviews import Draft, Filters

ACTION = "review_draft"     # what a ticket from show_draft is good for: one decision or one edit
KINDS = {"ac": "criterion", "test": "test"}
VERDICTS = {"ready": "ready to decide", "fix": "needs a fix", "reject": "can only be rejected"}
JOBS = {"ac": ("Agree on criteria", "Approve one if it says what the system should do."),
        "test": ("Check the tests", "Approve one if passing it would prove its criterion.")}
CLOSED = {"APPROVED": "It is approved, and that is final.",
          "REJECTED": "It is rejected, and that is final.",
          "EVAL": "It was made to score the AI, so it never needs a decision."}
# The web app's words for a missing AI check, and what is true when none was ever asked for.
NEVER_RAN = {"the AI fact-check gave no answer": "no AI fact-check ran: the user's own assistant wrote it",
             "it was edited after the AI checked it": "it was edited, and no AI fact-check ran",
             "the AI didn't rate how clear it is": "no AI rated how clear it is"}
LISTED = 25         # drafts per job in the text; the view has them all
QUOTED = 1500       # characters per source in the text; the view has it all
GATE = ("Only a person can approve, reject or edit this draft, by clicking in the view or in the web app. "
        "You can discuss it and explain concerns.")


def view_tools(apps: Apps) -> None:
    @view_tool(apps, "Review queue")
    def show_review_queue(ctx: Context, kind: str = "all", ac: str = ""):
        """The AI drafts that wait for a person, in the order to work through them: criteria to agree on and
        tests to check, each with its requirement, the release it blocks, and whether it can be approved as
        it stands. kind is all, ac (criteria) or test. ac keeps the drafts made from one criterion, such as
        AC-0092. Drafts nobody asked for in the app or here, such as samples from the command line, are only
        counted, unless ac names their criterion. REFERENCE project only: the other projects have no drafts to review here."""
        if (kind := kind.strip().lower()) not in ("all", *KINDS):
            raise Refused(f"There is no kind {kind}. Use all, ac or test.")
        ac = ac.strip().upper()
        with core.reading() as conn:
            drafts = reviews.waiting(conn)
        chosen = Filters(type=kind, ac=ac or "all")
        shown = [d for d in drafts if chosen.keep(d)]
        jobs = [{"kind": k, "title": title, "what": what, "drafts": [in_queue(d) for d in shown if d.kind == k]}
                for k, (title, what) in JOBS.items() if kind in ("all", k)]
        data = {"project": REFERENCE, "kind": kind, "ac": ac, "total": sum(chosen.has(d) for d in drafts),
                "others": sum(not chosen.has(d) for d in drafts), "shown": len(shown), "jobs": jobs}
        return reply(queue_text(data), "queue", data, link=app_url(chosen.url("/review")))

    @view_tool(apps, "Check an AI draft")
    def show_draft(ref: str, ctx: Context):
        """One AI draft with everything a reviewer needs: its text now, the criterion it comes from, the cited
        sources, what the checks found, open questions and earlier decisions. A person can then decide in the
        view. ref is 72 for a criterion and T72 for a test, as show_review_queue lists them. REFERENCE only."""
        with core.reading() as conn:
            return draft_reply(ctx, conn, ref.strip())

    @decision_tool(apps, "Approve or reject a draft")
    def decide_draft(ticket: str, reviewer: str, action: str, ctx: Context, note: str = ""):
        """Records a person's approval or rejection of the draft on their screen. Only the view can call it."""
        with core.redeem(ctx, ACTION, ticket) as subject, plainly():
            ref, who = subject["ref"], core.person(reviewer)
            with core.reading() as conn:        # found first: once decided, it has no place in the queue
                opened = reviews.load_draft(conn, ref, REFERENCE)
                following = reviews.place(conn, opened, Filters().around(opened)).next
            form = {"action": action, "reviewer": who, "note": note, "seen": subject["seen"]}
            done = reviews.save_decision(ref, form, core.writing, reviews.choose)
        with core.reading() as conn:
            row = next(r for r in decisions(conn, parse_item(ref)) if r["id"] == done)
            made = f" It is now {row['external_id']}." if row["external_id"] else ""
            return draft_reply(ctx, conn, ref, f"{label(row['action'])} {ref}, by {who}.{made}", following)

    @decision_tool(apps, "Edit a draft")
    def edit_draft(ticket: str, reviewer: str, ctx: Context, note: str = "", given: str | None = None,
                   when: str | None = None, then: str | None = None, title: str | None = None,
                   preconditions: str | None = None, steps: str | None = None, expected_result: str | None = None):
        """Saves a person's new text for the draft on their screen and runs the free checks again. An empty field
        stays as it was; steps are one per line. The draft still needs a decision. Only the view can call it."""
        text = {"given": given, "when": when, "then": then, "title": title, "preconditions": preconditions,
                "steps": steps, "expected_result": expected_result}
        with core.redeem(ctx, ACTION, ticket) as subject, plainly():
            ref, who = subject["ref"], core.person(reviewer)
            form = {k: v for k, v in text.items() if v and v.strip()}
            reviews.save_decision(ref, form | {"reviewer": who, "note": note, "seen": subject["seen"]},
                                  core.writing, reviews.change)
        with core.reading() as conn:
            return draft_reply(ctx, conn, ref, f"Edited {ref}, by {who}. It still needs a decision.")


@contextmanager
def plainly() -> Iterator[None]:
    """The gate's own refusals, as a reply in plain words."""
    try:
        yield
    except ReviewError as e:
        raise Refused(f"Not recorded. {sentence(reviews.why_refused(e))}") from e
    except HTTPException as e:              # from load_draft. Its hint names a terminal command, which is no use here.
        raise Refused(sentence(str(e.detail).partition(" Review it with")[0])) from e


def sentence(text: str) -> str:
    return f"{text[:1].upper()}{text[1:].rstrip('.')}."


def standing_of(d: dict) -> str:
    """" (P0, blocks R26.10)", or nothing."""
    facts = [*filter(None, [d["priority"]]), *(f"blocks {r}" for r in d["blocks"])]
    return f" ({', '.join(facts)})" if facts else ""


# --- The queue ----------------------------------------------------------------------------

def in_queue(d: Draft) -> dict:
    s = d.standing
    return {"ref": d.ref, "headline": d.headline, "requirement": d.state.requirement, "title": s.get("title", ""),
            "priority": s.get("priority"), "blocks": s.get("blocks", []), "ac": d.state.source_ac,
            "verdict": d.verdict, "why": d.why}


def queue_text(d: dict) -> str:
    n = d["others"]
    apart = (f"\n\n{n} more draft{'s' if n > 1 else ''}, which nobody asked for in the app or here, "
             f"{'are' if n > 1 else 'is'} in the web app under Other drafts: {app_url('/review?other=1')}" if n else "")
    return waiting_text(d) + apart


def waiting_text(d: dict) -> str:
    scope = f" from {d['ac']}" if d["ac"] else ""
    if not d["shown"]:
        kind = {"ac": "criteria drafts", "test": "test drafts"}.get(d["kind"], "AI drafts")
        rest = ("Next: get_readiness shows which requirements still need a test, and get_drafting_brief starts new "
                "drafts." if not d["total"] else
                f"Other drafts waiting: {d['total']}. Call show_review_queue without a filter to see them.")
        return f"No {kind}{scope} wait for a decision in {d['project']}. {rest}"
    lines = [f"{d['shown']} AI draft{'s' if d['shown'] > 1 else ''}{scope} waiting for a person in {d['project']}. "
             "None counts until a person approves it."]
    for job in d["jobs"]:
        lines += ["", f"{job['title']} ({len(job['drafts'])}). {job['what']}"]
        lines += [f"- {x['ref']} · {x['requirement']} {x['title']}{standing_of(x)} · from {x['ac']}: {x['headline']} "
                  f"[{VERDICTS[x['verdict']]}: {x['why']}]"
                  for x in job["drafts"][:LISTED]]
        if (more := len(job["drafts"]) - LISTED) > 0:
            lines.append(f"- and {more} more")
    return "\n".join([*lines, "", "show_draft opens one by its ref. Only a person can decide, in the view."])


# --- One draft ----------------------------------------------------------------------------

def draft_reply(ctx: Context, conn: Connection, ref: str, said: str = "", following: str | None = None):
    """The draft as it stands, with a ticket if it still needs a decision. said: what was just recorded."""
    with plainly():
        try:
            item = parse_item(ref)
        except ValueError as e:
            raise Refused(f"There is no draft {ref}. Use 72 for a criterion and T72 for a test.") from e
        ensure_review_tables(conn)
        # Read before the text: a decision made in between then makes the ticket out of date, and
        # can't pass for something the person saw.
        seen = reviews.last_decision(conn, reviews.item_ref(*item))
        d = reviews.load_draft(conn, ref, REFERENCE)
    place = reviews.place(conn, d, Filters().around(d))
    data = draft_data(reviews.facts(conn, d), place, by_assistant(conn, d)) | {"next": following or place.next}
    ticket = core.issue(ctx, ACTION, {"ref": d.ref, "seen": seen}) if data["open"] else None
    text = "\n\n".join(filter(None, [said, draft_text(data)]))
    return reply(text, "draft", data, link=app_url(f"/review/{d.ref}"), ticket=ticket)


def by_assistant(conn: Connection, d: Draft) -> bool:
    """Whether the user's own assistant wrote it (drafting.py), so no AI fact-check or rating ever ran."""
    table = "test_candidate" if d.kind == "test" else "ac_candidate"
    return conn.execute(text(f"""
        SELECT c.provider FROM {table} x JOIN grounded_output o ON o.id = x.grounded_output_id
        JOIN llm_call c ON c.id = o.answer_call_id WHERE x.id = :id"""), {"id": d.state.id}).scalar() == CLIENT


def draft_data(f: dict, place: reviews.Place, by_assistant: bool) -> dict:
    d, s, source = f["d"], f["s"], f["source"]
    waiting = next((x for x in place.drafts if x.ref == d.ref), None)
    standing = waiting.standing if waiting else {}
    judged = f["made"]["verdict"] or {}
    return {
        "ref": d.ref, "kind": d.kind, "noun": KINDS[d.kind], "project": REFERENCE, "open": s.status == "DRAFT",
        "status": label(s.status), "closed": CLOSED.get(s.status, ""), "replaced": s.status == "DRAFT" and not waiting,
        "position": place.position, "waiting": place.total,
        "requirement": s.requirement, "title": f["req_title"], "priority": standing.get("priority"),
        "blocks": standing.get("blocks", []), "current": s.current, "edited": s.edited,
        "test_type": label(s.current["test_type"]) if d.kind == "test" else None,
        "editable": list(reviews.EDITABLE if d.kind == "test" else reviews.FIELDS) if d.verdict != "reject" else [],
        "values": s.test_values if d.kind == "test" else [],
        "ac": s.source_ac, "criterion": source["criterion"] if source else None,
        "criterion_status": label(source["status"]) if source else None,
        "verdict": d.verdict, "in_the_way": d.in_the_way,
        "look_at": [NEVER_RAN.get(x, x) for x in f["look_at"]] if by_assistant else f["look_at"],
        "by_assistant": by_assistant, "check": label(s.check_status),
        "problems": [{"what": label(p["problem"]), "detail": p["detail"]} for p in s.problems],
        "fact_check": {"verdict": label(judged["verdict"]), "good": judged["verdict"] == "SUPPORTED",
                       "reason": judged.get("reason", "")} if judged.get("verdict") else None,
        "clarity": {"label": label(s.classifier_label) if s.classifier_label else "Not rated",
                    "good": s.classifier_label == "TESTABLE",
                    "reasons": f["made"]["reasons"] or []} if d.kind == "ac" else None,
        "questions": s.open_questions,
        "sources": [{"id": c, "text": f["passages"].get(c)} for c in f["cited"]],
        "history": [{"action": label(h["action"]), "reviewer": h["reviewer"], "at": h["decided_at"], "note": h["note"],
                     "made": h["external_id"], "diff": h["diff"]} for h in f["history"]]}


def draft_text(d: dict) -> str:
    now = d["current"]
    if d["kind"] == "test":
        http = f" (HTTP {now['expected_status']} from {now['endpoint']})" if now["expected_status"] else ""
        body = [f"Title: {now['title']} ({d['test_type']})", f"Setup: {now['preconditions']}", "Steps:",
                *(f"{i}. {step}" for i, step in enumerate(now["steps"], 1)), f"Expected result: "
                f"{now['expected_result']}{http}"]
        body += [f"Value: {v['name']} = {v['value']} ({v['source'].lower()}, {v['cite'] or 'no source'})"
                 for v in d["values"]]
    else:
        body = [f"{field.capitalize()}: {now[field]}" for field in reviews.FIELDS]
    if d["open"]:
        state = {"ready": "It can be approved as it stands.", "fix": "It can't be approved until it is fixed: ",
                 "reject": "It can only be rejected, and editing can't change that: "}[d["verdict"]]
        state += "" if d["verdict"] == "ready" else "; ".join(d["in_the_way"]) + "."
        if d["look_at"] and d["verdict"] == "ready":
            state += f" Approving needs a note, because {', and '.join(d['look_at'])}."
        if d["replaced"]:
            state += " A newer run replaced it, so it is no longer in the queue."
    else:
        state = d["closed"]
    checks = [f"Fixed checks: {d['check']}", *(f"- {p['what']}: {p['detail']}" for p in d["problems"])]
    fact = d["fact_check"]
    checks.append(f"AI fact-check: {fact['verdict']}. {fact['reason']}" if fact else
                  "AI fact-check: none ran, because the user's own assistant wrote this draft" if d["by_assistant"] else
                  "AI fact-check: no answer")
    if d["clarity"]:
        checks.append(" ".join([f"AI rating of how clear it is: {d['clarity']['label']}.", *d["clarity"]["reasons"]]))
    if d["edited"] and not d["by_assistant"]:
        checks.append("The AI checks read the text before a person edited it.")
    parts = [[f"Draft {d['ref']}, an AI-written {d['noun']} for {d['requirement']} {d['title']}{standing_of(d)}, "
              f"project {d['project']}", state], ["The draft now:", *body],
             [f"It {'should prove' if d['kind'] == 'test' else 'rewrites'} {d['ac']}"
              + (f" ({d['criterion_status']}): {d['criterion']}" if d["criterion"]
                 else ", which is no longer in the project.")],
             checks]
    if d["questions"]:
        parts.append(["Open questions for the requirement owner, from the whole run:",
                      *(f"- {q}" for q in d["questions"])])
    parts.append(["Sources it cites:", *(f"[{s['id']}] {short(s['text'])}" for s in d["sources"])] if d["sources"]
                 else ["It cites no source."])
    if d["history"]:
        parts.append(["Decisions so far, newest first:", *(
            f"- {h['action']} by {h['reviewer']} on {h['at']:%Y-%m-%d}" + (f", as {h['made']}" if h["made"] else "")
            + (f": {h['note']}" if h["note"] else "") for h in d["history"])])
    return "\n\n".join("\n".join(p) for p in [*parts, *([[GATE]] if d["open"] else [])])


def short(text: str | None) -> str:
    if text is None:
        return "This source no longer exists."
    return text if len(text) <= QUOTED else f"{text[:QUOTED]}… (cut here; the view shows all of it)"
