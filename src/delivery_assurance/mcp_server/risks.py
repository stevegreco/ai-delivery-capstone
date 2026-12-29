"""Accepting a risk that blocks a release, or withdrawing an acceptance.

risk_acceptance.record keeps every rule: which reasons a person may accept, and that a name and a
reason are given. This shows the risk, and passes on what the person clicked.
"""

from collections import Counter
from urllib.parse import quote

from mcp.server.apps import Apps
from mcp.server.mcpserver import Context
from sqlalchemy import Connection, text

from delivery_assurance import risk_acceptance
from delivery_assurance.mcp_server import core
from delivery_assurance.mcp_server.core import (Refused, app_url, decision_tool, project_of, release_of, reply,
                                                view_tool)
from delivery_assurance.readiness import Readiness, assess
from delivery_assurance.risk_acceptance import AcceptanceError, evidence_id
from delivery_assurance.web import items
from delivery_assurance.web.guided.next_steps import can_accept
from delivery_assurance.web.guided.shell import address
from delivery_assurance.web.reasons import Row, reason_rows

LISTED = 25     # rows per list in the text; the view has them all
DECIDE = "decide_risk"
ACTIONS = {"accept": "ACCEPT", "withdraw": "REVOKE"}
MEANS = ("Accepting means the release rules stop counting this reason. The risk is still there, and the record is "
         "permanent: a withdrawal is added as a new record.")
HUMAN = ("Only a person can accept or withdraw a risk, by clicking in the view or in the web app. Explain the risk if "
         "asked, but don't suggest a reason to give: it has to be the person's own.")


def view_tools(apps: Apps) -> None:
    @view_tool(apps, "Accepted risks")
    def show_risk(release: str, ctx: Context, rule: str = "", item: str = "", project: str = "REFERENCE"):
        """The risks in a release that a person may accept, the acceptances in force (who, when, why) and their
        history. With both rule and item (such as OPEN_S2_DEFECT and DEF-0040, as get_readiness gives them): that one
        risk, the record behind it, its evidence, what else blocks the release, and whether a person may accept it or
        why not. The person decides in the view; you can't. A risk is accepted only if this says so. Works for every
        project."""
        rule, item = rule.strip().upper(), item.strip()
        if bool(rule) != bool(item):
            raise Refused("Give both the rule and the item, such as OPEN_S2_DEFECT and DEF-0040, or neither to list "
                          "the release's risks.")
        with core.reading() as conn:
            key = project_of(conn, project).key
            release = release_of(conn, release, key)
            if not item:
                data = everything(conn, release, key)
                return reply(list_text(data), "risk", data, link=app_url(address(key, release, "/decisions")))
            data = one(conn, release, key, rule, item)
        ticket = None
        if data["acceptance"] or data["can_accept"]:
            ticket = core.issue(ctx, DECIDE, {"project": key, "release": release, "rule": data["rule"],
                                              "item": data["item"], "accepted": bool(data["acceptance"]),
                                              "last": last(data["history"])})
        return reply(f"{one_text(data)}\n\n{HUMAN}", "risk", data, link=link_of(data), ticket=ticket)

    @decision_tool(apps, "Accept or withdraw a risk")
    def decide_risk(ticket: str, reviewer: str, reason: str, action: str, ctx: Context):
        """Records that a person accepted the risk on screen, or withdrew its acceptance. Only the view calls this."""
        with core.redeem(ctx, DECIDE, ticket) as s:
            who = core.person(reviewer)
            if action not in ACTIONS:
                raise Refused("Choose to accept the risk or to withdraw its acceptance.")
            if (action == "withdraw") != s["accepted"]:
                raise Refused("This risk was already accepted when you opened it, so you can only withdraw it."
                              if s["accepted"] else "This risk wasn't accepted when you opened it, so there is nothing "
                              "to withdraw.")
            where = {"release": s["release"], "rule": s["rule"], "item": s["item"], "project": s["project"]}
            with core.writing() as conn:
                # The web app's lock, so a click there and a click here wait for each other.
                conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                             {"key": f"risk {s['project']} {s['release']} {s['rule']} {s['item']}"})
                if last(past(conn, s["release"], s["project"], s["rule"], s["item"])) != s["last"]:
                    raise Refused("Someone else decided on this risk after you opened it, so nothing was recorded. "
                                  "Open it again to see what they decided.")
                try:
                    new = risk_acceptance.record(conn, accepted_by=who, reason=reason, action=ACTIONS[action], **where)
                except AcceptanceError as e:
                    raise Refused(f"Nothing was recorded: {e}.") from e
                data = one(conn, s["release"], s["project"], s["rule"], s["item"])
            data["recorded"] = {"id": evidence_id(new), "action": action, "by": who}
            did = "accepted the risk of" if action == "accept" else "withdrew the acceptance of"
            return reply(f"{evidence_id(new)}: {who} {did} {s['item']} ({s['rule']}) in {s['release']} "
                         f"({s['project']}).\n{now_text(data)}", "risk", data, link=link_of(data))


# --- What the release says ------------------------------------------------------------------

def past(conn: Connection, release: str, project: str, rule: str = "", item: str = "") -> list[dict]:
    """Every acceptance and withdrawal, newest first, for the release or for one of its reasons."""
    return [{**r, "id": evidence_id(r["id"])} for r in reversed(risk_acceptance.history(conn, release, project))
            if not item or (r["rule"], r["item"]) == (rule, item)]


def last(history: list[dict]) -> str | None:
    return history[0]["id"] if history else None


def with_rows(conn: Connection, result: Readiness, project: str) -> list[tuple[dict, Row]]:
    rows = {rule: iter(found) for rule, found in reason_rows(conn, result.release, result.reasons, project).items()}
    return [(r, next(rows[r["rule"]])) for r in result.reasons]     # reason_rows keeps the order within a rule


def brief(reason: dict, row: Row) -> dict:
    return {"rule": reason["rule"], "item": reason["item"], "impact": reason["impact"], "title": row.title,
            "requirement": reason["requirement"], "priority": reason["priority"], "what": row.what,
            "owner": row.owner, "detail": reason["detail"], "can_accept": can_accept(reason)}


def in_force(conn: Connection, release: str, project: str) -> dict[tuple[str, str], dict]:
    return {k: {**a, "id": evidence_id(a["id"])} for k, a in risk_acceptance.current(conn, release, project).items()}


def everything(conn: Connection, release: str, project: str) -> dict:
    result = assess(conn, release, project)
    found = with_rows(conn, result, project)
    counted = {(r["rule"], r["item"]) for r, _ in found if r["impact"] == "ACCEPTED_RISK"}
    return {"project": project, "release": release, "decision": result.decision,
            "blocked": sum(r["impact"] == "BLOCKED" for r in result.reasons),
            "acceptable": [brief(r, row) for r, row in found if can_accept(r)],
            "accepted": [{**a, "applies": k in counted} for k, a in in_force(conn, release, project).items()],
            "history": past(conn, release, project)}


def one(conn: Connection, release: str, project: str, rule: str, item: str) -> dict:
    # History first: a decision made while this reads makes the ticket out of date, never the screen.
    decided = past(conn, release, project)
    result = assess(conn, release, project)
    found, accepted = with_rows(conn, result, project), in_force(conn, release, project)
    named = (rule, item.lower())
    reason, row = next(((r, w) for r, w in found if (r["rule"], r["item"].lower()) == named), (None, None))
    # A record outlives its reason, as when the defect was closed. An acceptance can still be withdrawn then.
    match = (rule, reason["item"]) if reason else next(
        ((h["rule"], h["item"]) for h in decided if (h["rule"], h["item"].lower()) == named), None)
    if match is None:
        raise Refused(f"The rules give no {rule} reason for {item} in {release} ({project}). It may be resolved. "
                      "get_readiness lists the reasons there are now.")
    item = match[1]
    blocking = [(r, w) for r, w in found if r["impact"] == "BLOCKED" and r is not reason]
    ids = reason["evidence"] if reason else [item]
    titles, kinds = items.titles(conn, ids, project), items.kinds(conn, ids, project)
    acceptance = accepted.get(match)
    return {"project": project, "release": release, "rule": rule, "item": item, "decision": result.decision,
            "blocked": sum(r["impact"] == "BLOCKED" for r in result.reasons),
            "reason": brief(reason, row) if reason else None,
            "record": items.record(conn, item, project),
            "evidence": [{"id": i, "kind": kinds.get(i, ""), "title": titles.get(i, "")} for i in ids],
            "others": [brief(r, w) for r, w in blocking],
            "can_accept": bool(reason and can_accept(reason)), "why_not": why_not(reason, acceptance),
            "acceptance": acceptance,
            "history": [h for h in decided if (h["rule"], h["item"]) == match]}


def why_not(reason: dict | None, acceptance: dict | None) -> str:
    if acceptance or (reason and can_accept(reason)):
        return ""
    if reason is None:
        return "The rules no longer give this reason, so there is nothing to accept."
    if reason["rule"] == "OPEN_S1_DEFECT":
        return "It is a critical defect. The rules allow no exception, so it has to be fixed and closed."
    if reason["impact"] != "BLOCKED":
        return "It doesn't block the release, so there is nothing to accept."
    return ("The rules allow a person to accept only a high-severity defect, or a top-priority requirement without a "
            "test.")


def link_of(d: dict) -> str:
    path = f"/risk/{quote(d['rule'])}/{quote(d['item'])}" if d["reason"] else "/decisions"
    return app_url(address(d["project"], d["release"], path))


# --- In words -------------------------------------------------------------------------------

def reasons_block(n: int) -> str:
    return f"{n} reason{'' if n == 1 else 's'} still block{'s' if n == 1 else ''} it"


def now_text(d: dict) -> str:
    return f"{d['release']} is now {d['decision']}" + (f": {reasons_block(d['blocked'])}." if d["blocked"] else ".")


def said(a: dict) -> str:
    return f"{a['accepted_by']}, {a['recorded_at']:%Y-%m-%d %H:%M}: {a['reason']}"


def capped(rows: list[dict], line, listed: int = LISTED) -> list[str]:
    more = len(rows) - listed
    return [f"- {line(r)}" for r in rows[:listed]] + ([f"- and {more} more"] if more > 0 else [])


def past_line(h: dict) -> str:
    return f"{h['id']} {h['rule']} {h['item']} {'accepted' if h['action'] == 'ACCEPT' else 'withdrawn'} by {said(h)}"


def list_text(d: dict) -> str:
    fixed = d["blocked"] - len(d["acceptable"])
    state = f", {reasons_block(d['blocked'])}" if d["blocked"] else ""
    lines = [f"{d['release']} ({d['project']}): {d['decision']}{state}", "",
             f"Reasons a person may accept ({len(d['acceptable'])}):",
             *(capped(d["acceptable"], lambda r: f"{r['rule']} {r['item']} ({r['requirement']} {r['priority']} "
                                                 f"{r['title']}): {r['detail']}") or ["- none"])]
    if fixed:
        lines.append(f"The other {fixed} that block can't be accepted: they have to be resolved.")
    lines += ["", f"Acceptances in force ({len(d['accepted'])}):",
              *(capped(d["accepted"], lambda a: f"{a['id']} {a['rule']} {a['item']} by {said(a)}"
                       + ("" if a["applies"] else " (matches no reason now, so it changes nothing)")) or ["- none"])]
    if d["history"]:
        lines += ["", "History, newest first:", *capped(d["history"], past_line)]
    return "\n".join([*lines, "", MEANS, HUMAN])


def one_text(d: dict) -> str:
    r, a, rec = d["reason"], d["acceptance"], d["record"]
    lines = [f"{d['rule']} {d['item']} in {d['release']} ({d['project']})"]
    if r:
        lines += [f"{r['requirement']} {r['priority']} {r['title']}", r["detail"]]
    else:
        lines.append("The rules no longer give this reason, so accepting or withdrawing changes nothing now.")
    if r and r["owner"]:
        lines.append(f"Owner: {r['owner']}")
    if rec:
        more = [f"{k.replace('_', ' ')}: {v}" for k, v in rec["fields"].items() if k != "source_row"]
        lines.append(f"Record {d['item']}: {'; '.join(more)} (source: {rec['source_file']}, "
                     f"row {rec['fields'].get('source_row', '?')})")
    lines.append("Evidence: " + ", ".join(f"{e['id']} {e['title']}".strip() for e in d["evidence"]))
    if a:
        lines.append(f"Accepted: yes, {a['id']} by {said(a)}")
    else:
        lines.append("Accepted: no. " + ("A person may accept it." if d["can_accept"]
                                         else f"Nobody can accept it: {d['why_not']}"))
    rules = ", ".join(f"{n} {rule}" for rule, n in Counter(o["rule"] for o in d["others"]).items())
    lines.append(f"{d['release']} is {d['decision']}. Other reasons that block it: {rules or 'none'}.")
    if d["history"]:
        lines += ["History, newest first:", *capped(d["history"], past_line, 10)]
    return "\n".join([*lines, "", MEANS])
