"""Compare models on quality, tokens, cost and latency (W6-03): `uv run model-eval`.

    uv run model-eval --repeat 3                          # the default model answers and judges
    uv run model-eval --model claude-sonnet-5-6 --judge-model claude-haiku-5-5 --repeat 3
    uv run model-eval --report                            # rebuild the report; free

Each run does three real tasks, --repeat times each:
  classify   the 15 hand-labeled ACs, and the 6 AMBIGUITY goldens
  tests      G-005 and G-009: generate tests for 4 ACs, judge them, match them to the golden
  summary    G-030: one readiness summary and its judge

Every call is logged in llm_call under this run's eval_run, and every token, cost and latency
figure is read back from there. Quality comes from checks that don't depend on the judge where
possible: hand labels, and the citation and completeness checks in code. What a model says
about another model's answer is reported in its own column.

Writes eval/model_runs/<label>.json and eval/results/model-comparison.md.
"""

import argparse
import json
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timezone
from decimal import Decimal

from dotenv import load_dotenv
from sqlalchemy import Connection, text

from delivery_assurance.ac_rule import classify_by_rule
from delivery_assurance.db import get_engine
from delivery_assurance.eval_ac_classifier import load_cases, run_claude
from delivery_assurance.eval_golden import run_scenario
from delivery_assurance.gen_tests_cli import GOLDEN_ACS
from delivery_assurance.golden import ROOT, load_scenarios
from delivery_assurance.golden_match import ensure_golden_tables
from delivery_assurance.golden_scorers import Options
from delivery_assurance.golden_tests import expected_items
from delivery_assurance.llm import PRICES_PER_MTOK, default_model, eval_run
from delivery_assurance.llm.usage import ensure_table

RUNS = ROOT / "eval" / "model_runs"
OUT_MD = ROOT / "eval" / "results" / "model-comparison.md"
WORKERS = 10
# $0.90 by the Dec 2026 llm_call averages on Opus 5.5, plus margin: Haiku wrote more tokens than
# Opus and overshot the plain figure by 12%.
OPUS_COST_PER_REPEAT = Decimal("1.30")
ASK_ABOVE = Decimal("1.00")
GOLDENS = ("AMBIGUITY", "TEST_GENERATION", "SECURITY", "DELIVERY_READINESS")  # the ones that call a model


# --- Run -----------------------------------------------------------------------

def estimate(models: set[str], repeat: int) -> Decimal | None:
    """Upper estimate: Opus token counts at the dearest chosen model's output price."""
    if not models <= set(PRICES_PER_MTOK):
        return None
    dearest = max(PRICES_PER_MTOK[m][1] for m in models)
    return OPUS_COST_PER_REPEAT * repeat * dearest / 20


def golden_job(s, opts: Options, n: int) -> dict:
    with get_engine().connect() as conn:
        return {**run_scenario(conn, s, opts), "repeat": n}


def label_job(case: dict, llm_options: dict, n: int) -> dict:
    r = run_claude(case, llm_options)
    return {"ac": case["ac_id"], "repeat": n, "human": case["human"], "got": r["llm"],
            "call_id": r["call_id"]}


def execute(tag: str, llm_options: dict, judge_model: str | None, repeat: int) -> tuple[list, list]:
    """The judge is always named, so it keeps the default effort when the answer's changes.
    All jobs run WORKERS at a time. The first classification runs alone, so it writes the
    prompt cache once and the rest read it."""
    opts = Options(llm_options=llm_options, judge_model=judge_model)
    cases = load_cases()
    goldens = [s for s in load_scenarios() if s.category in GOLDENS]
    with eval_run(tag), ThreadPoolExecutor(WORKERS) as pool:
        first = label_job(cases[0], llm_options, 1)

        def submit(fn, *args):      # a thread doesn't inherit eval_run by itself
            return pool.submit(copy_context().run, fn, *args)
        # The slow test-generation jobs go first, so they don't end up running alone.
        golden = [submit(golden_job, s, opts, n) for n in range(1, repeat + 1)
                  for s in sorted(goldens, key=lambda s: s.category == "AMBIGUITY")]
        labels = [submit(label_job, c, llm_options, n) for n in range(1, repeat + 1)
                  for c in cases if (n, c["ac_id"]) != (1, cases[0]["ac_id"])]
        return [first, *(f.result() for f in labels)], [f.result() for f in golden]


# --- Measure: everything below is read back from the log --------------------------

BY_PROMPT = """
    SELECT prompt_version, model, count(*) AS calls,
           sum(input_tokens + cache_read_tokens + cache_write_tokens) AS tokens_in,
           sum(cache_read_tokens) AS cached, sum(output_tokens) AS tokens_out,
           sum(cost_usd) AS cost, percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50_ms,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_ms,
           count(*) FILTER (WHERE stop_reason <> 'end_turn') AS bad_stops
    FROM llm_call WHERE eval_run = :tag GROUP BY 1, 2 ORDER BY sum(cost_usd) DESC NULLS LAST"""

# One row per workflow, from its traces: what a user waits and pays for one result.
BY_WORKFLOW = """
    SELECT workflow, count(*) AS runs, sum(tokens) AS tokens, sum(cost) AS cost,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY ms) AS p50_ms
    FROM (SELECT workflow, trace_id, sum(cost_usd) AS cost, sum(latency_ms) AS ms,
                 sum(input_tokens + cache_read_tokens + cache_write_tokens + output_tokens) AS tokens
          FROM llm_call WHERE eval_run = :tag AND workflow IS NOT NULL GROUP BY 1, 2) t
    GROUP BY workflow"""

TESTS = """
    SELECT count(*) AS total, count(*) FILTER (WHERE t.check_status <> 'BLOCKED') AS usable,
           count(*) FILTER (WHERE t.check_status = 'FLAGGED') AS flagged
    FROM test_candidate t JOIN grounded_output g ON g.id = t.grounded_output_id
    JOIN llm_call c ON c.id = g.answer_call_id WHERE c.eval_run = :tag"""

MATCHED = """
    SELECT count(m.test_candidate_id) AS covered
    FROM golden_match m JOIN llm_call c ON c.id = m.match_call_id WHERE c.eval_run = :tag"""

SUMMARIES = """
    SELECT count(*) AS total, count(*) FILTER (WHERE s.status IN ('OK', 'FLAGGED')) AS usable,
           count(*) FILTER (WHERE s.status = 'FLAGGED') AS flagged
    FROM readiness_summary s JOIN llm_call c ON c.id = s.answer_call_id WHERE c.eval_run = :tag"""


def items_asked(repeat: int) -> int:
    """What the goldens ask for, over all repeats. Counted from the goldens, not from
    golden_match: a repeat with no usable tests writes no rows there, and would drop out of
    the total instead of counting as nothing covered."""
    return repeat * sum(len(expected_items(s.expected_analysis)) for s in load_scenarios()
                        if s.id in GOLDEN_ACS)


def plain(row) -> dict:
    return {k: float(v) if isinstance(v, (Decimal, float)) else v for k, v in row.items()}


def measure(conn: Connection, tag: str, repeat: int) -> dict:
    def rows(sql: str) -> list[dict]:
        return [plain(r) for r in conn.execute(text(sql), {"tag": tag}).mappings()]
    return {"prompts": rows(BY_PROMPT), "workflows": {r["workflow"]: r for r in rows(BY_WORKFLOW)},
            "tests": rows(TESTS)[0], "matched": {"items": items_asked(repeat), **rows(MATCHED)[0]},
            "summaries": rows(SUMMARIES)[0]}


def label_quality(labels: list[dict]) -> dict:
    """right / total, how many ACs changed label between repeats, and the per-class recall
    that a single percentage hides."""
    by_ac, by_class = defaultdict(set), defaultdict(Counter)
    for r in labels:
        by_ac[r["ac"]].add(r["got"])
        by_class[r["human"]][r["got"] == r["human"]] += 1
    return {"right": sum(r["got"] == r["human"] for r in labels), "total": len(labels),
            "flipped": sum(len(v) > 1 for v in by_ac.values()), "acs": len(by_ac),
            "per_class": {k: f"{c[True]}/{c.total()}" for k, c in sorted(by_class.items())}}


def clear_or_not(answers: list[dict]) -> tuple[int, int]:
    """(unclear ACs passed as TESTABLE, clear ACs flagged). Mixing up AMBIGUOUS and INCOMPLETE
    still sends the AC back to its owner; these two errors change what happens next."""
    return (sum(a["human"] != "TESTABLE" and a["got"] == "TESTABLE" for a in answers),
            sum(a["human"] == "TESTABLE" and a["got"] != "TESTABLE" for a in answers))


# --- Report ----------------------------------------------------------------------

def per(cost: float | None, n: int) -> str:
    """Cost per useful result. No useful result means no price, not a price of zero."""
    return f"${cost / n:.5f}" if cost is not None and n else "n/a"


def of(n: int, total: int) -> str:
    return f"{n}/{total} ({n / total:.0%})" if total else "n/a"


def who(run: dict) -> str:
    m = run["meta"]
    return f"{m['model'].removeprefix('claude-')} ({m['effort']}) / {m['judge'].removeprefix('claude-')}"


def workflow_cells(run: dict, name: str, useful: int, made: int) -> str:
    w = run["workflows"].get(name)
    if not w:
        return "n/a | n/a | n/a | n/a"
    return (f"{w['tokens'] / made if made else 0:,.0f} | ${w['cost'] or 0:.4f} | "
            f"{per(w['cost'], useful)} | {w['p50_ms'] / 1000:.1f} s")


def render(runs: list[dict]) -> str:
    rule = Counter(classify_by_rule(c["ac_text"]).label == c["human"] for c in load_cases())
    lines = ["# Model comparison (W6-03)", "",
             "Generated by `uv run model-eval --report` from `eval/model_runs/`. Models are shown as "
             "answer (effort) / judge; the judge always runs at the default effort. Cost covers every call of the workflow, judge included. "
             "Time is the median sum of one workflow's calls, measured with up to "
             f"{WORKERS} calls in parallel.", "",
             "## Check whether an acceptance criterion is clear", "",
             "Quality: agreement with the 15 hand labels. The goldens' 6 ambiguity cases are easier, "
             "so they are scored apart. Tokens, cost and time cover both.", "",
             "| Models | Labels right | By class | Unclear passed as clear | Clear flagged | ACs that changed label | Goldens passed "
             "| Tokens per AC | Total cost | Cost per right answer | Time |", "|---" * 11 + "|",
             f"| vague-word rule, no AI | {of(rule[True], rule.total())} | | | | 0 | | 0 | $0 | $0 | 0 s |"]
    for r in runs:
        q, w = r["labels"], r["workflows"].get("ac-classifier")
        amb = [g for g in r["goldens"] if g["category"] == "AMBIGUITY"]
        passed = sum(g["status"] == "PASS" for g in amb)
        cells = workflow_cells(r, "ac-classifier", q["right"] + passed, w["runs"] if w else 0)
        passed_bad, flagged_good = clear_or_not(q["answers"])
        classes = ", ".join(f"{k[0]} {v}" for k, v in q["per_class"].items())
        lines.append(f"| {who(r)} | {of(q['right'], q['total'])} | {classes} | {passed_bad} | {flagged_good} | {q['flipped']} of {q['acs']} "
                     f"| {of(passed, len(amb))} | {cells} |")
    lines += ["", "## Draft test cases", "",
              "Usable: passed the citation and value checks in code. Golden items: what the golden says "
              "the tests should cover, as matched by the judge model.", "",
              "| Models | Usable tests | Flagged by judge | Golden items covered | Tokens per test "
              "| Total cost | Cost per usable test | Time per AC |", "|---" * 8 + "|"]
    for r in runs:
        t, m = r["tests"], r["matched"]
        lines.append(f"| {who(r)} | {of(t['usable'], t['total'])} | {t['flagged']} "
                     f"| {of(m['covered'], m['items'])} "
                     f"| {workflow_cells(r, 'test-generation', t['usable'], t['total'])} |")
    lines += ["", "## Explain release readiness", "",
              "Usable: cites real evidence and leaves out no blocker, checked in code.", "",
              "| Models | Usable summaries | Flagged by judge | Tokens per summary | Total cost "
              "| Cost per usable summary | Time |", "|---" * 7 + "|"]
    for r in runs:
        s = r["summaries"]
        lines.append(f"| {who(r)} | {of(s['usable'], s['total'])} | {s['flagged']} "
                     f"| {workflow_cells(r, 'readiness-summary', s['usable'], s['total'])} |")
    lines += ["", "## Where the tokens go", "",
              "| Models | Prompt | Model | Calls | Input per call | From cache | Output per call | Cost "
              "| Median / p95 time | Cut off or refused |", "|---" * 10 + "|"]
    for r in runs:
        for p in r["prompts"]:
            n = p["calls"]
            lines.append(
                f"| {who(r)} | {p['prompt_version']} | {p['model'].removeprefix('claude-')} | {n} "
                f"| {p['tokens_in'] / n:,.0f} | {p['cached'] / p['tokens_in']:.0%} | {p['tokens_out'] / n:,.0f} "
                f"| ${p['cost'] or 0:.4f} | {p['p50_ms'] / 1000:.1f} / {p['p95_ms'] / 1000:.1f} s "
                f"| {p['bad_stops']} |")
    lines += ["", "## Golden scenarios that did not pass", ""]
    failed = [(r, g) for r in runs for g in r["goldens"] if g["status"] != "PASS"]
    lines += [f"- {who(r)}, repeat {g['repeat']}, {g['scenario']}: {g['status']}, got {g['got']}. "
              f"{g['detail']}" for r, g in failed] or ["None."]
    lines += ["", "## Limits", "",
              "- The classifier prompt was tuned on these 15 ACs with Opus 5.5. They are not held-out data.",
              "- They follow 5 text patterns, so repeats show stability, not 45 independent cases.",
              "- A judge from the same model as the answer can share its blind spots. Compare judge "
              "columns only between runs with the same judge.",
              "", "## Runs", "", "| Models | Run | Commit | Repeats | Total cost |", "|---" * 5 + "|"]
    lines += [f"| {who(r)} | `{r['meta']['tag']}` | `{r['meta']['commit']}` | {r['meta']['repeat']} "
              f"| ${sum(p['cost'] or 0 for p in r['prompts']):.4f} |" for r in runs]
    return "\n".join(lines) + "\n"


def load_runs() -> list[dict]:
    """The saved runs, oldest first."""
    return sorted((json.loads(p.read_text()) for p in RUNS.glob("*.json")),
                  key=lambda r: r["meta"]["tag"].split("@")[-1])


def comparison(runs: list[dict]) -> list[dict]:
    """The report's main figures as data, for the AI quality page (W8-14): one row per run and job.
    `good` of `total` is labels right, or outputs that passed the checks in code. As in the report,
    cost covers the judge, and a clear-or-not check that a golden asks for counts as useful too."""
    rows = []
    for r in runs:
        labels, tests, summaries = r["labels"], r["tests"], r["summaries"]
        goldens = sum(g["category"] == "AMBIGUITY" and g["status"] == "PASS" for g in r["goldens"])
        missed, flagged = clear_or_not(labels["answers"])
        for workflow, good, total, useful, extra in (
                ("ac-classifier", labels["right"], labels["total"], labels["right"] + goldens,
                 {"unclear_passed": missed, "clear_flagged": flagged}),
                ("test-generation", tests["usable"], tests["total"], tests["usable"],
                 {"flagged": tests["flagged"], "golden_covered": r["matched"]["covered"],
                  "golden_items": r["matched"]["items"]}),
                ("readiness-summary", summaries["usable"], summaries["total"], summaries["usable"],
                 {"flagged": summaries["flagged"]})):
            w = r["workflows"].get(workflow)
            cost = w["cost"] if w else None
            rows.append({"task": workflow, "model": r["meta"]["model"], "effort": r["meta"]["effort"],
                         "judge_model": r["meta"]["judge"], "good": good, "total": total,
                         "cost_usd": cost, "cost_per_useful_usd": cost / useful if cost is not None and useful else None,
                         "median_ms": w["p50_ms"] if w else None,
                         "prompt_versions": sorted(p["prompt_version"] for p in r["prompts"]
                                                   if p["prompt_version"].startswith(workflow + "@")),
                         "run": r["meta"]["tag"], "commit": r["meta"]["commit"], "repeats": r["meta"]["repeat"],
                         **extra})
    return rows


def write_report() -> None:
    runs = load_runs()
    OUT_MD.write_text(render(runs))
    print(f"Wrote {OUT_MD.relative_to(ROOT)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", help="answer model (default: LLM_MODEL)")
    ap.add_argument("--judge-model", help="judge model (default: the answer model)")
    ap.add_argument("--effort", default="medium", help="effort of the answer calls")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--label", help="file name; default is built from the models and effort")
    ap.add_argument("--yes", action="store_true", help=f"go ahead above ${ASK_ABOVE}")
    ap.add_argument("--report", action="store_true", help="only rebuild the report; no cost")
    a = ap.parse_args()
    load_dotenv()
    if a.report:
        return write_report()
    model = a.model or default_model()
    judge = a.judge_model or model
    cost = estimate({model, judge}, a.repeat)
    print(f"{model} ({a.effort}) answers, {judge} judges, {a.repeat} repeat(s): "
          + (f"about ${cost:.2f} or less." if cost is not None else "price unknown."))
    if (cost is None or cost > ASK_ABOVE) and not a.yes:
        sys.exit("Re-run with --yes to spend that.")
    label = a.label or f"{model}_{a.effort}_judge-{judge}".replace("claude-", "")
    tag = f"{label}@{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
    with get_engine().begin() as conn:  # once, before the threads could race to do it
        ensure_table(conn)
        ensure_golden_tables(conn)
    commit = subprocess.run(["git", "describe", "--always", "--dirty"], capture_output=True,
                            text=True, cwd=ROOT).stdout.strip()
    labels, goldens = execute(tag, {"model": model, "effort": a.effort}, judge, a.repeat)
    with get_engine().connect() as conn:
        result = {"meta": {"tag": tag, "model": model, "effort": a.effort, "judge": judge,
                           "repeat": a.repeat, "commit": commit},
                  "labels": {**label_quality(labels), "answers": labels},
                  "goldens": goldens, **measure(conn, tag, a.repeat)}
    RUNS.mkdir(parents=True, exist_ok=True)
    (RUNS / f"{label}.json").write_text(json.dumps(result, indent=1) + "\n")
    write_report()
    print(f"Labels {result['labels']['right']}/{result['labels']['total']}, goldens "
          f"{dict(Counter(g['status'] for g in goldens))}, "
          f"spent ${sum(p['cost'] or 0 for p in result['prompts']):.4f}")


if __name__ == "__main__":
    main()
