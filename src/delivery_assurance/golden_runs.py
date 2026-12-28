"""Golden evaluations as data (W8-14): what the AI quality page reads.

Each `uv run golden-eval` saves one JSON file in eval/results/golden-runs/. Files, not a table:
they are committed next to the reports, so a fresh clone can show the score without a paid run.

A value that wasn't recorded is None, never a guess. The run of W8-02 was imported from
eval/baselines/golden-w8-02.json, which didn't keep everything; its `source` says what is missing.
"""

import json
import re
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

from sqlalchemy import Connection, inspect, text

from delivery_assurance.golden import ROOT, Scenario, load_scenarios

RUNS = ROOT / "eval" / "results" / "golden-runs"

# Why a scenario failed, in the order the page lists them.
GROUPS = {
    "DIFFERENT_RULE": ("The question expects a different rule",
                       "The question wants a review for every S3 or S4 defect, even a closed one. The policy "
                       "(Doc 05 §4) names only S1 and S2, and the app follows the policy."),
    "MISSED_DOCUMENT": ("The answer missed a document",
                        "The answer didn't cite every document the question needs."),
    "MISSED_POINT": ("The answer missed a point",
                     "Something the answer has to say wasn't in any claim that passed the source check."),
    "WRONG_RESULT": ("The result was different", "The app reached another result than the one expected."),
    "ERROR": ("The scenario couldn't run", "Something broke before there was a result to score."),
}


def explain_failure(row: dict) -> tuple[str, str] | None:
    """(group, reason in plain words) for a scenario that failed, from what the scorer recorded.
    None if it passed or wasn't run. The phrases matched here are the ones golden_scorers writes."""
    if row["status"] == "ERROR":
        return "ERROR", f"It stopped with an error: {row['detail']}"
    if row["status"] != "FAIL":
        return None
    detail = row["detail"]
    if row["category"] == "DEFECT_IMPACT" and row["got"] in ("INFO", "NO_IMPACT"):
        effect = ("the app lists it for information only" if row["got"] == "INFO"
                  else "it doesn't affect the release")
        named = re.match(r"(\S+) (\S+) (\w+)", detail)
        defect = (f"{named[1]}, an {named[2]} defect with status {named[3].replace('_', ' ').lower()}"
                  if named else "this defect")
        return "DIFFERENT_RULE", (f"The question wants a review for {defect}. The policy names only S1 and S2, "
                                  f"so {effect}.")
    if row["got"] == "ANSWER_INCOMPLETE":
        docs = re.findall(r"no citation of (\S+?)( \(not retrieved\))?(?=;|$)", detail)
        points = re.findall(r"doesn't state: ([^;]+)", detail)
        why = [f"Search didn't find {d}, so the answer couldn't cite it." if missed
               else f"Search found {d}, but no supported claim cites it." for d, missed in docs]
        why += [f"No supported claim says: {p}." for p in points]
        if counts := re.search(r"(\d+) of (\d+) claims supported", detail):
            why.append(f"{counts[1]} of {counts[2]} claims were fully supported by their sources.")
        return "MISSED_POINT" if points else "MISSED_DOCUMENT", " ".join(why)
    if row["got"] != row["expected"]:
        return "WRONG_RESULT", f"Expected {row['expected']}, got {row['got']}. {detail}"
    return "WRONG_RESULT", ("The result was right, but it named other requirements than expected: "
                            f"{', '.join(row.get('requirements') or []) or 'none'}. {detail}")


def scenario_view(row: dict, s: Scenario) -> dict:
    """One scored row with its question and, for a failure, the reason."""
    group, why = explain_failure(row) or (None, None)
    recall, docs = row["doc_recall"], row.get("documents")
    expected = sorted(s.expected_documents)
    missing = None              # not scored
    if recall == 1:
        missing = []
    elif recall is not None and docs is not None:
        missing = [d for d in expected if d not in docs]
    return {"id": s.id, "question": s.request, "category": s.category, "status": row["status"],
            "passed": row["status"] == "PASS", "expected": row["expected"], "got": row["got"],
            "why_group": group, "why": why,
            "expected_requirements": sorted(s.expected_requirements), "found_requirements": row.get("requirements"),
            "expected_documents": expected, "found_documents": docs, "missing_documents": missing,
            "document_recall": recall, "cost_usd": row["cost_usd"] if row["status"] != "ERROR" else None,
            "evidence": row["detail"], "reference": row["reference"]}


def build(rows: list[dict], meta: dict, *, started_at: datetime | None, finished_at: datetime,
          calls: list[dict] | None, label: str | None = None, source: str | None = None) -> dict:
    """One run as stored. calls: calls_of(), or None if they weren't recorded."""
    scenarios = {s.id: s for s in load_scenarios()}
    count = Counter(r["status"] for r in rows)
    return {"label": label, "started_at": started_at and started_at.isoformat(timespec="seconds"),
            "finished_at": finished_at.isoformat(timespec="seconds"), **meta, "source": source,
            "total": len(rows), "passed": count["PASS"], "failed": count["FAIL"],
            "not_scored": len(rows) - count["PASS"] - count["FAIL"],
            "cost_usd": round(sum(r["cost_usd"] for r in rows), 6), "calls": calls,
            "scenarios": [scenario_view(r, scenarios[r["scenario"]]) for r in rows]}


def calls_of(conn: Connection, tag: str) -> list[dict]:
    """Prompts and models the run really used, read back from the call log."""
    if not inspect(conn).has_table("llm_call"):
        return []
    rows = conn.execute(text("""
        SELECT prompt_version, model, count(*) AS calls, sum(cost_usd) AS cost_usd,
               count(*) FILTER (WHERE cost_usd IS NULL) AS unpriced
        FROM llm_call WHERE eval_run = :tag GROUP BY 1, 2 ORDER BY 1, 2"""), {"tag": tag}).mappings()
    return [{**r, "cost_usd": None if r["cost_usd"] is None else float(r["cost_usd"])} for r in rows]


def git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT)
    except OSError:             # no git here
        return None
    return out.stdout.strip() or None


def save(run: dict, folder: Path | None = None) -> Path:
    folder = folder or RUNS
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.fromisoformat(run["finished_at"]).strftime("%Y-%m-%dT%H%M%SZ")
    path = folder / f"{stamp}{'-' + run['label'] if run['label'] else ''}.json"
    path.write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n")
    return path


def load_all(folder: Path | None = None) -> list[dict]:
    """Every saved run, newest first."""
    runs = [json.loads(p.read_text()) for p in (folder or RUNS).glob("*.json")]
    return sorted(runs, key=lambda r: datetime.fromisoformat(r["finished_at"]), reverse=True)


def latest_full(runs: list[dict]) -> dict | None:
    """The newest run that scored every scenario. A free run (--skip-llm), or one where scenarios
    broke, is kept but doesn't replace the score: it says nothing about the scenarios it left out."""
    return next((r for r in runs if r["total"] and not r["not_scored"]), None)
