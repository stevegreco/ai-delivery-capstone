"""Review generated AC candidates from the command line (W5-04).

    uv run review list                    # DRAFT candidates from each AC's latest run
    uv run review list --ac AC-0044 --status ALL --all-runs
    uv run review show 78                 # text, checks, judge, classifier, open questions, history
    uv run review approve 78 [--note "..."]
    uv run review edit 79 --then "..." [--given/--when "..."] [--note "..."]
    uv run review reject 87 --note "cites only DOC-06 §2, no target"
    uv run review log                     # every decision, newest first
    uv run review stale                   # approvals whose requirement version changed (D8)

The reviewer is `git config user.name` unless --reviewer is given. No LLM calls.
"""

import argparse
import sys
import textwrap

from sqlalchemy import Connection, text

from delivery_assurance.db import get_engine
from delivery_assurance.llm.usage import UsageBase
from delivery_assurance.review import (ReviewError, approve, criterion_text, default_reviewer,
                                       edit, load_state, reject)

WRAP = 100


def wrap(s: str, indent: str = "    ") -> str:
    return textwrap.fill(s, WRAP, initial_indent=indent, subsequent_indent=indent)


# --- Read-only views -----------------------------------------------------------

def cmd_list(conn: Connection, args) -> None:
    rows = conn.execute(text("""
        WITH latest AS (SELECT project, source_ac, max(grounded_output_id) AS run
                        FROM ac_candidate GROUP BY project, source_ac)
        SELECT c.id, c.source_ac, c.requirement, c.position, c.check_status,
               coalesce(c.classifier_label, '-') AS label, c.status, c.then,
               jsonb_array_length(coalesce(g.answer->'open_questions', '[]')) AS questions,
               EXISTS (SELECT 1 FROM review_decision d WHERE d.candidate_id = c.id
                       AND d.action = 'EDIT') AS edited
        FROM ac_candidate c
        JOIN grounded_output g ON g.id = c.grounded_output_id
        JOIN latest l ON l.project = c.project AND l.source_ac = c.source_ac
        WHERE (:all_runs OR c.grounded_output_id = l.run)
          AND (:status = 'ALL' OR c.status = :status)
          AND (CAST(:ac AS text) IS NULL OR c.source_ac = :ac)
        ORDER BY c.source_ac, c.grounded_output_id, c.position"""),
        {"all_runs": args.all_runs, "status": args.status, "ac": args.ac}).all()
    print(f"{'id':>4}  {'AC':<8} {'req':<8} # {'check':<8} {'classifier':<11} {'status':<9} {'Q':>2} then")
    for r in rows:
        mark = "*" if r.edited else " "
        print(f"{r.id:>4}{mark} {r.source_ac:<8} {r.requirement:<8} {r.position} "
              f"{r.check_status:<8} {r.label:<11} {r.status:<9} {r.questions:>2} {r.then[:56]}")
    print(f"\n{len(rows)} candidate(s); * = edited; Q = open questions from its run. "
          "Approvable without a note: check OK, classifier TESTABLE, unedited, Q = 0.")


def cmd_show(conn: Connection, args) -> None:
    s = load_state(conn, args.id)
    c = conn.execute(text("""
        SELECT c.verdict, c.classifier_reasons, g.answer->'open_questions' AS questions,
               a.criterion AS source_text, a.status AS source_status
        FROM ac_candidate c JOIN grounded_output g ON g.id = c.grounded_output_id
        LEFT JOIN acceptance_criterion a ON a.external_id = c.source_ac
        WHERE c.id = :id"""), {"id": s.id}).mappings().one()
    print(f"Candidate {s.id} for {s.source_ac} ({c['source_status']}) on {s.requirement}"
          f" — {s.status}")
    print(wrap(f"Rewrites: {c['source_text']}"))
    print("\nCurrent text" + (" (edited)" if s.edited else "") + ":")
    print(wrap(criterion_text(s.current)))
    print(f"\nCites: {', '.join(s.cited_chunk_ids) or 'nothing'}")
    print(f"Check: {s.check_status}")
    for p in s.problems:
        print(f"  ! {p['problem']}: {p['detail']}")
    if c["verdict"]:
        print(wrap(f"Judge (original text): {c['verdict']['verdict']}: {c['verdict']['reason']}", ""))
    print(f"Classifier (original text): {s.classifier_label or 'not rated'}")
    if s.classifier_label != "TESTABLE":
        for reason in c["classifier_reasons"] or []:
            print(wrap(f"- {reason}"))
    if c["questions"]:
        print("\nOpen questions for the requirement owner:")
        for q in c["questions"]:
            print(wrap(f"- {q}"))
    history(conn, s.id)
    if s.status == "DRAFT":
        if s.check_status == "BLOCKED":
            print("\nBLOCKED: edit or reject")
        elif s.needs_note:
            print(f"\nApprove needs --note: {'; '.join(s.note_reasons())}")
        else:
            print("\nApprovable without a note")


def history(conn: Connection, candidate_id: int | None) -> None:
    rows = conn.execute(text("""
        SELECT id, decided_at, action, reviewer, check_status, note, diff, external_id,
               requirement, requirement_version, candidate_id
        FROM review_decision
        WHERE CAST(:id AS integer) IS NULL OR candidate_id = :id
        ORDER BY id DESC"""), {"id": candidate_id}).mappings().all()
    print("\nDecisions:" if rows else "\nNo decisions yet.")
    for d in rows:
        ac = f" -> {d['external_id']}" if d["external_id"] else ""
        print(f"  #{d['id']} {d['decided_at']:%Y-%m-%d %H:%M} {d['action']:<7} candidate "
              f"{d['candidate_id']}{ac} by {d['reviewer']} ({d['check_status']}; "
              f"{d['requirement']} v{d['requirement_version']})")
        if d["note"]:
            print(wrap(f"note: {d['note']}", "      "))
        for line in (d["diff"] or "").splitlines()[2:]:   # skip the ---/+++ header
            print(f"      {line}")


def cmd_stale(conn: Connection, args) -> None:
    """D8: approvals whose requirement has a different version now. What to do
    about them (re-review, regenerate) is W6-01's decision; this only lists them."""
    rows = conn.execute(text("""
        SELECT d.id, d.external_id, d.requirement, d.requirement_version, r.version
        FROM review_decision d
        JOIN ac_candidate c ON c.id = d.candidate_id
        JOIN project p ON p.key = c.project
        LEFT JOIN requirement r ON r.project_id = p.id AND r.external_id = d.requirement
        WHERE d.action = 'APPROVE'
          AND r.version IS DISTINCT FROM d.requirement_version
        ORDER BY d.id""")).all()
    for r in rows:
        print(f"#{r.id} {r.external_id}: approved on {r.requirement} v{r.requirement_version}, "
              f"now {'v' + r.version if r.version else 'missing'}")
    print(f"{len(rows)} stale approval(s)")


# --- Actions ---------------------------------------------------------------------

def cmd_approve(conn, args):
    decision, ac = approve(conn, args.id, args.reviewer, args.note)
    print(f"Approved candidate {args.id} as {ac} (decision #{decision})")


def cmd_edit(conn, args):
    decision, problems = edit(conn, args.id, args.reviewer, args.note,
                              given=args.given, when=args.when, then=args.then)
    print(f"Edited candidate {args.id} (decision #{decision}): "
          + ("BLOCKED" if problems else "passes the deterministic checks"))
    for p in problems:
        print(f"  ! {p['problem']}: {p['detail']}")


def cmd_reject(conn, args):
    decision = reject(conn, args.id, args.reviewer, args.note)
    print(f"Rejected candidate {args.id} (decision #{decision})")


def main() -> None:
    ap = argparse.ArgumentParser(prog="review", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("--status", default="DRAFT", choices=["DRAFT", "APPROVED", "REJECTED", "ALL"])
    p.add_argument("--ac")
    p.add_argument("--all-runs", action="store_true",
                   help="include candidates from earlier generation runs")
    sub.add_parser("show").add_argument("id", type=int)
    sub.add_parser("log")
    sub.add_parser("stale")
    for name in ("approve", "edit", "reject"):
        p = sub.add_parser(name)
        p.add_argument("id", type=int)
        p.add_argument("--note", required=name == "reject")
        p.add_argument("--reviewer")
    for field in ("given", "when", "then"):
        sub.choices["edit"].add_argument(f"--{field}")
    args = ap.parse_args()

    commands = {"list": cmd_list, "show": cmd_show, "stale": cmd_stale,
                "log": lambda conn, a: history(conn, None),
                "approve": cmd_approve, "edit": cmd_edit, "reject": cmd_reject}
    try:
        if args.cmd in ("approve", "edit", "reject"):
            args.reviewer = args.reviewer or default_reviewer()
        with get_engine().begin() as conn:   # one transaction: refused means nothing written
            UsageBase.metadata.create_all(conn, checkfirst=True)
            commands[args.cmd](conn, args)
    except ReviewError as e:
        sys.exit(f"refused: {e}")
