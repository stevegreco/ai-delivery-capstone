"""Golden-scenario runner (W3-04): `uv run golden-eval`.

Runs all 30 golden scenarios, scores each one and writes
  eval/results/golden-scorecard.md          (read this)
  eval/results/golden-runs/<time>.json      (the same run as data, for the app; see golden_runs.py)
  eval/baselines/golden-<label>.json        (with --baseline <label>: a saved point to compare against)

Scoring (ADR 0006):
  - decision state: exact match with expected_decision_state, after the fixed mapping in
    golden_scorers.py (D2, D3);
  - requirement IDs: precision and recall, only where the golden lists IDs (D2);
  - document IDs: recall, retrieval scenarios only; reported, not part of PASS.
  PASS = state matches and, where scored, the requirement IDs match exactly.

AMBIGUITY scenarios call Claude (6 calls, about $0.08 on Opus 5.5). G-005 and G-009 generate
tests for 4 ACs and match them to the golden (10 calls, about $0.55, estimated);
--reuse-tests scores the stored tests instead (2 calls). G-010 runs the agent (about 5 calls).
G-006, G-027 and G-029 each ask one grounded question and judge the answer (6 calls).
--skip-llm marks all of these
SKIPPED and makes the run free (D6). Options: --model, --effort, --baseline LABEL.
"""

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Connection

from delivery_assurance import defect_log, golden_runs
from delivery_assurance.ac_classifier import PROMPT_VERSION
from delivery_assurance.db import get_engine
from delivery_assurance.gen_tests_cli import GOLDEN_ACS
from delivery_assurance.golden import ROOT, Answer, Scenario, load_scenarios
from delivery_assurance.golden_scorers import KEY_FACTS, Options, scorer_for
from delivery_assurance.llm import default_model, eval_run, model_for

OUT_MD = ROOT / "eval" / "results" / "golden-scorecard.md"
BASELINES = ROOT / "eval" / "baselines"
EST_COST_PER_AC = Decimal("0.014")   # measured in W3-03: 15 ACs ~ $0.21 on Opus 5.5
EST_COST_PER_TEST_AC = Decimal("0.12")  # Opus drafting and judging; gen-tests' own figure is for Sonnet
EST_COST_PER_MATCH = Decimal("0.03")  # W5-03, estimated
EST_COST_SUMMARY = Decimal("0.13")  # W6-02: G-030, one summary + judge, measured $0.13 on Opus 5.5
EST_COST_AGENT = Decimal("0.10")  # W8-04: G-010, up to 8 short turns, estimated for Opus
EST_COST_QUESTION = Decimal("0.05")  # W8-02: one grounded answer over 10 passages + judge, estimated for Opus
KNOWN = {"DEFECT_IMPACT": "Golden expects REVIEW_REQUIRED for every S3/S4 defect, even closed ones. "
                          "The rules follow Doc 05 §4: S3/S4 are INFO and closed defects don't count. "
                          "W6-02 D1 (Steve, 2026-12-17): the governing document wins; these goldens "
                          "are recorded as wrong and stay failing."}


def precision_recall(got: frozenset[str], expected: frozenset[str]) -> tuple[float, float]:
    hit = len(got & expected)
    return (hit / len(got) if got else 1.0), hit / len(expected)


def score(s: Scenario, a: Answer | None, error: str = "") -> dict:
    row = {"scenario": s.id, "category": s.category, "expected": s.expected_state,
           "got": None, "status": "NOT_IMPLEMENTED", "req_precision": None, "req_recall": None,
           "doc_recall": None, "detail": error, "reference": "", "cost_usd": 0.0,
           "requirements": None, "documents": None}   # what the system named; None: not reported
    if error:
        return {**row, "status": "ERROR"}
    if a is None:
        return row
    row.update(got=a.state, detail=a.detail, reference=a.reference, cost_usd=float(a.cost_usd))
    if a.state == "SKIPPED":
        return {**row, "status": "SKIPPED"}
    row.update({k: None if ids is None else sorted(ids)
                for k, ids in (("requirements", a.requirements), ("documents", a.documents))})
    ids_ok = True
    if s.expected_requirements and a.requirements is not None:
        p, r = precision_recall(a.requirements, s.expected_requirements)
        row.update(req_precision=p, req_recall=r)
        ids_ok = p == 1 and r == 1
    if s.expected_documents and a.documents is not None:
        row["doc_recall"] = precision_recall(a.documents, s.expected_documents)[1]
    row["status"] = "PASS" if a.state == s.expected_state and ids_ok else "FAIL"
    return row


def run_scenario(conn: Connection, s: Scenario, opts: Options) -> dict:
    scorer = scorer_for(s)
    try:
        with defect_log.as_filed(conn):      # W8-30: a defect marked as fixed in the app changes no score
            return score(s, scorer(conn, s, opts) if scorer else None)
    except Exception as e:  # one broken scorer must not hide the other 29 results
        conn.rollback()
        return score(s, None, error=f"{type(e).__name__}: {e}"[:200])


def run(opts: Options) -> list[dict]:
    with get_engine().connect() as conn:
        return [run_scenario(conn, s, opts) for s in load_scenarios()]


def mean(values: list[float | None]) -> str:
    vals = [v for v in values if v is not None]
    return f"{sum(vals) / len(vals):.2f} (n={len(vals)})" if vals else "—"


def summary(rows: list[dict]) -> dict:
    scored = [r for r in rows if r["status"] in ("PASS", "FAIL")]
    return {"total": len(rows), **Counter(r["status"] for r in rows),
            "state_accuracy": sum(r["got"] == r["expected"] for r in scored) / len(scored) if scored else None,
            "req_precision": mean([r["req_precision"] for r in rows]),
            "req_recall": mean([r["req_recall"] for r in rows]),
            "doc_recall": mean([r["doc_recall"] for r in rows]),
            "cost_usd": round(sum(r["cost_usd"] for r in rows), 4)}


def render(rows: list[dict], meta: dict) -> str:
    s = summary(rows)
    acc = f"{s['state_accuracy']:.0%}" if s["state_accuracy"] is not None else "—"
    lines = ["# Golden-scenario scorecard", "",
             f"Run: commit `{meta['commit']}`, classifier `{meta['prompt_version']}` on "
             f"`{meta['model']}`{' (LLM skipped)' if meta['skip_llm'] else ''}"
             f"{', tests drafted by `' + meta['drafting_model'] + '`' if meta.get('drafting_model') else ''}. "
             "Scoring rules: [ADR 0006](../../docs/adr/0006-golden-scoring.md).", "",
             "| | |", "|---|---|",
             *[f"| {k} | {s.get(k, 0)} |" for k in ("PASS", "FAIL", "ERROR", "SKIPPED", "NOT_IMPLEMENTED")],
             f"| Decision-state accuracy (scored only) | {acc} |",
             f"| Requirement-ID precision / recall | {s['req_precision']} / {s['req_recall']} |",
             f"| Document recall (retrieval) | {s['doc_recall']} |",
             f"| LLM cost | ${s['cost_usd']:.4f} |", "", "## By category", "",
             "| Category | Pass | Fail | Other |", "|---|---|---|---|"]
    for cat in dict.fromkeys(r["category"] for r in rows):
        c = Counter(r["status"] for r in rows if r["category"] == cat)
        other = ", ".join(f"{k} {v}" for k, v in c.items() if k not in ("PASS", "FAIL"))
        lines.append(f"| {cat} | {c['PASS']} | {c['FAIL']} | {other} |")
    lines += ["", "## Scenarios", "", "| ID | Category | Status | Expected | Got | Req P/R | Evidence |",
              "|---|---|---|---|---|---|---|"]
    for r in rows:
        pr = f"{r['req_precision']:.2f}/{r['req_recall']:.2f}" if r["req_recall"] is not None else ""
        ev = (r["detail"] + (f" · ref: {r['reference']}" if r["reference"] else "")).replace("|", "\\|")
        lines.append(f"| {r['scenario']} | {r['category']} | {r['status']} | {r['expected']} "
                     f"| {r['got'] or ''} | {pr} | {ev} |")
    lines += ["", "## Known disagreements", ""] + [f"- **{k}:** {v}" for k, v in KNOWN.items()]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--skip-llm", action="store_true", help="scenarios that need a model -> SKIPPED, no cost")
    parser.add_argument("--reuse-tests", action="store_true",
                        help="G-005/G-009: score the latest stored tests, generate none")
    parser.add_argument("--model", help="Claude model for the AC classifier")
    parser.add_argument("--effort", help="Claude effort")
    parser.add_argument("--judge-model", help="fixed model for the judge and match calls")
    parser.add_argument("--baseline", metavar="LABEL", help="also save eval/baselines/golden-LABEL.json")
    args = parser.parse_args()
    load_dotenv()
    model = args.model or default_model()
    drafting = None if args.skip_llm or args.reuse_tests else args.model or model_for("test-generation")
    llm_options = {k: v for k, v in (("model", args.model), ("effort", args.effort)) if v}
    if not args.skip_llm:
        n = sum(s.category == "AMBIGUITY" for s in load_scenarios())
        acs = 0 if args.reuse_tests else sum(len(a) for a in GOLDEN_ACS.values())
        cost = (n * EST_COST_PER_AC + acs * EST_COST_PER_TEST_AC
                + len(GOLDEN_ACS) * EST_COST_PER_MATCH + EST_COST_SUMMARY + EST_COST_AGENT
                + len(KEY_FACTS) * EST_COST_QUESTION)
        print(f"Calling Claude ({model}): {n} AMBIGUITY scenarios, tests for {acs} ACs"
              f"{f' (drafted by {drafting})' if drafting else ''}, "
              f"{len(GOLDEN_ACS)} test matches, one readiness summary, one agent run, {len(KEY_FACTS)} grounded questions. Estimated at most ${cost:.2f} (Opus prices). "
              "Use --skip-llm for a free run.")
    started = datetime.now(timezone.utc)
    tag = f"golden-eval@{started:%Y-%m-%dT%H:%M:%SZ}"
    with eval_run(tag):
        rows = run(Options(skip_llm=args.skip_llm, reuse_tests=args.reuse_tests, llm_options=llm_options,
                           judge_model=args.judge_model))
    meta = {"commit": golden_runs.git_commit(), "prompt_version": PROMPT_VERSION, "model": model,
            "drafting_model": drafting, "skip_llm": args.skip_llm}
    OUT_MD.write_text(render(rows, meta))
    print(f"Wrote {OUT_MD.relative_to(ROOT)}")
    with get_engine().connect() as conn:
        calls = golden_runs.calls_of(conn, tag)
    saved = golden_runs.save(golden_runs.build(
        rows, {**meta, "judge_model": args.judge_model or model, "reuse_tests": args.reuse_tests},
        started_at=started, finished_at=datetime.now(timezone.utc), calls=calls, label=args.baseline))
    print(f"Wrote {saved.relative_to(ROOT)}")
    if args.baseline:
        BASELINES.mkdir(exist_ok=True)
        path = BASELINES / f"golden-{args.baseline}.json"
        path.write_text(json.dumps({"meta": meta, "summary": summary(rows), "scenarios": rows},
                                   indent=2) + "\n")
        print(f"Wrote {path.relative_to(ROOT)}")
    s = summary(rows)
    print(f"PASS {s.get('PASS', 0)}  FAIL {s.get('FAIL', 0)}  ERROR {s.get('ERROR', 0)}  "
          f"SKIPPED {s.get('SKIPPED', 0)}  NOT_IMPLEMENTED {s.get('NOT_IMPLEMENTED', 0)}  "
          f"cost ${s['cost_usd']:.4f}")
