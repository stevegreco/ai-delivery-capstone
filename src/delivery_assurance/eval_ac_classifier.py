"""Compare the AC classifiers and the vague-word rule with your labels: `uv run eval-ac-classifier`.

W3-03 "done when": agreement rate plus a list of disagreements. Runs every
labeled AC in eval/labels/ac_labels.csv through
  - the rule (free, deterministic),
  - Claude (`--classifier claude`, the default; 15 ACs ~ $0.21 on Opus 5.5), and/or
  - the OpenAI Decisions API (`--classifier decisions`; 15 ACs well under $0.01).
`--classifier both` runs the two side by side.

`--repeat N` sends every AC N times with the SAME input. That separates two
questions the first run mixed up: does the model flip on an identical input
(noise), or on the same AC text under a different parent requirement (context)?

Writes eval/results/ac-classifier.md (summary, read this) and
eval/results/ac-classifier-outputs.csv (every answer, one row per AC per run).
Options: --model, --effort (Claude only, default from .env), --rule-only (no LLM calls),
--rescore (re-score the saved outputs CSV against the current labels; no LLM calls).
"""

import argparse
import csv
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

from delivery_assurance import ac_classifier, ac_decision
from delivery_assurance.ac_classifier import MalformedOutput, classify_ac
from delivery_assurance.ac_rule import classify_by_rule
from delivery_assurance.db import get_engine

ROOT = Path(__file__).parents[2]
LABELS = ROOT / "eval" / "labels" / "ac_labels.csv"
OUT_MD = ROOT / "eval" / "results" / "ac-classifier.md"
OUT_CSV = ROOT / "eval" / "results" / "ac-classifier-outputs.csv"
LABEL_ORDER = ["TESTABLE", "AMBIGUOUS", "INCOMPLETE", "MALFORMED", "REFUSED"]
SHORT = {"TESTABLE": "T", "AMBIGUOUS": "A", "INCOMPLETE": "I"}
NAMES = {"rule": "Vague-word rule", "llm": "Claude", "dec": "Decisions"}


def load_cases() -> list[dict]:
    """Each labeled AC with its text and its parent requirement's text."""
    with LABELS.open() as f:
        labels = list(csv.DictReader(f))
    with get_engine().connect() as conn:
        rows = {r.ac_id: r for r in conn.execute(text("""
            SELECT a.external_id AS ac_id, a.criterion, r.external_id AS req_id,
                   r.title || ': ' || coalesce(r.description, '') AS req_text
            FROM acceptance_criterion a JOIN requirement r ON r.id = a.requirement_id
            WHERE a.external_id = ANY(:ids)"""), {"ids": [l["acceptance_criterion_id"] for l in labels]})}
    return [{"ac_id": l["acceptance_criterion_id"], "human": l["label"], "unsure": l["unsure"],
             "ac_text": rows[l["acceptance_criterion_id"]].criterion,
             "req_id": rows[l["acceptance_criterion_id"]].req_id,
             "req_text": rows[l["acceptance_criterion_id"]].req_text} for l in labels]


def run_claude(case: dict, llm_options: dict) -> dict:
    try:
        answer, result = classify_ac(case["ac_text"], case["req_text"], **llm_options)
        return dict(llm=answer.label, confidence=answer.confidence,
                    reasons=" | ".join(answer.reasons), rewrite=answer.suggested_rewrite,
                    cost=result.cost_usd or Decimal(0), call_id=result.call_id, model=result.model)
    except MalformedOutput as e:
        return dict(llm="MALFORMED", confidence="", reasons=str(e.error)[:200], rewrite="",
                    cost=e.result.cost_usd or Decimal(0), call_id=e.result.call_id,
                    model=e.result.model)


def probs_text(probabilities: dict[str, float]) -> str:
    """{'TESTABLE': 0.31, ...} -> 'T 0.31 / A 0.62 / I 0.07'"""
    return " / ".join(f"{SHORT.get(k, k)} {v:.2f}" for k, v in probabilities.items())


def run_decisions(case: dict) -> dict:
    d = ac_decision.label_ac(case["ac_text"], case["req_text"])
    return dict(dec="REFUSED" if d.refused else d.choice, dec_conf=d.confidence,
                dec_probs=probs_text(d.probabilities), dec_cost=d.cost_usd or Decimal(0),
                dec_call_id=d.call_id, dec_model=d.model)


def run_case(case: dict, run: int, which: set[str], llm_options: dict) -> dict:
    rule = classify_by_rule(case["ac_text"])
    out = {**case, "run": run, "rule": rule.label, "rule_terms": ", ".join(rule.matched)}
    if "claude" in which:
        out.update(run_claude(case, llm_options))
    if "decisions" in which:
        out.update(run_decisions(case))
    return out


def agreement(results: list[dict], key: str) -> str:
    hits = sum(r[key] == r["human"] for r in results)
    return f"{hits}/{len(results)} ({hits / len(results):.0%})"


def confusion(results: list[dict], key: str) -> list[str]:
    counts = Counter((r["human"], r[key]) for r in results)
    cols = [l for l in LABEL_ORDER if any(c[1] == l for c in counts)] or ["TESTABLE"]
    lines = ["| you \\ " + key + " | " + " | ".join(cols) + " |", "|---" * (len(cols) + 1) + "|"]
    for h in [l for l in LABEL_ORDER if any(c[0] == l for c in counts)]:
        lines.append(f"| {h} | " + " | ".join(str(counts[h, c]) for c in cols) + " |")
    return lines


def stability(results: list[dict], key: str) -> list[str]:
    """One row per AC: its label on every run. Two checks, kept apart:
    - repeat: the same AC (same text, same requirement) got more than one label;
    - context: ACs sharing a text got different majority labels."""
    runs = defaultdict(list)
    for r in results:
        runs[r["ac_id"]].append(r[key])
    texts = {r["ac_id"]: r["ac_text"] for r in results}
    text_no = {t: i + 1 for i, t in enumerate(dict.fromkeys(texts.values()))}
    lines = ["| AC | text # | labels across runs |", "|---|---|---|"]
    lines += [f"| {ac} | {text_no[texts[ac]]} | {', '.join(SHORT.get(l, l) for l in labels)} |"
              for ac, labels in runs.items()]
    flipped = [ac for ac, labels in runs.items() if len(set(labels)) > 1]
    majority = {ac: Counter(labels).most_common(1)[0][0] for ac, labels in runs.items()}
    by_text = defaultdict(set)
    for ac, label in majority.items():
        by_text[texts[ac]].add(label)
    split = [text_no[t] for t, labels in by_text.items() if len(labels) > 1]
    n_runs = len(next(iter(runs.values())))
    lines += ["", f"- Same input, repeated ({n_runs} runs): "
              + (f"{len(flipped)} AC(s) flipped: {', '.join(flipped)}." if flipped else
                 "no AC ever changed label." if n_runs > 1 else "not measured (1 run)."),
              "- Same text, different requirement: "
              + (f"text # {', '.join(map(str, sorted(split)))} got different majority labels."
                 if split else "every shared text got the same majority label.")]
    return lines


def disagreements(results: list[dict], key: str) -> list[str]:
    rows = [r for r in results if r[key] != r["human"]]
    if not rows:
        return ["None."]
    lines = ["| AC | run | you | " + key + " | why (" + key + ") |", "|---|---|---|---|---|"]
    for r in rows:
        why = (r["reasons"] if key == "llm" else
               f"probabilities: {r['dec_probs']}" if key == "dec" else
               f"vague: {r['rule_terms']}" if r["rule_terms"] else "no vague term")
        lines.append(f"| {r['ac_id']} | {r['run']} | {r['human']}{' (unsure)' if r['unsure'] else ''} "
                     f"| {r[key]} | {why.replace('|', '/')} |")
    return lines


def cost_line(results: list[dict], name: str, cost_key: str, id_key: str) -> str:
    ids = [r[id_key] for r in results]
    return (f"{name} cost for this run: ${sum(r[cost_key] for r in results):.4f}, logged in "
            f"`llm_call` (ids {min(ids)}–{max(ids)}).")


def report(results: list[dict], which: set[str], repeat: int) -> str:
    keys = ["rule"] + (["llm"] if "claude" in which else []) + (["dec"] if "decisions" in which else [])
    lines = ["# AC classifiers vs your labels (W3-03)", "",
             f"{len(results) // repeat} hand-labeled ACs from `eval/labels/ac_labels.csv`, "
             f"{repeat} run(s) each. They follow 5 text patterns, 3 ACs each (some copies differ by one domain word), each under its "
             "own parent requirement.", "",
             "## Agreement (all runs)", "", "| Classifier | Agreement with you |", "|---|---|",
             f"| {NAMES['rule']} | {agreement(results, 'rule')} |"]
    if "llm" in keys:
        lines.append(f"| Claude (`{ac_classifier.PROMPT_VERSION}`, {results[0]['model']}) "
                     f"| {agreement(results, 'llm')} |")
    if "dec" in keys:
        lines.append(f"| Decisions (`{ac_decision.PROMPT_VERSION}`, {results[0]['dec_model']}) "
                     f"| {agreement(results, 'dec')} |")
    lines.append("")
    if "llm" in keys:
        lines.append(cost_line(results, "Claude", "cost", "call_id"))
    if "dec" in keys:
        lines.append(cost_line(results, "Decisions", "dec_cost", "dec_call_id"))
    for key in keys:
        lines += ["", f"## Confusion: {NAMES[key]}", "", *confusion(results, key)]
    for key in keys[1:]:
        lines += ["", f"## Stability: {NAMES[key]}", "", *stability(results, key)]
    for key in keys[1:] + ["rule"]:
        once = results if key != "rule" else [r for r in results if r["run"] == 1]
        lines += ["", f"## Disagreements: {NAMES[key]}", "", *disagreements(once, key)]
    missing = [l for l in ("TESTABLE", "AMBIGUOUS", "INCOMPLETE")
               if not any(r["human"] == l for r in results)]
    lines += ["", "## Caveats", ""]
    if missing:
        lines.append(f"- No labeled AC is {', '.join(f'`{l}`' for l in missing)}, "
                     "so agreement on that label isn't measured.")
    lines += ["- Claude helped shape the labels for patterns 1, 2 and 4 (reasons, the tie-break "
              "rule, a relabel after seeing model outputs; see the labeling guide's revision "
              "history), so Claude agreeing on those is not independent evidence.",
              "- Decisions returns no reasons; its 'why' column is the label probabilities.",
              "- 5 text patterns is a smoke test, not a benchmark.", ""]
    return "\n".join(lines)


def write_outputs(results: list[dict]) -> None:
    fields = ["ac_id", "run", "req_id", "human", "unsure", "rule", "rule_terms",
              "llm", "confidence", "reasons", "rewrite", "cost", "call_id",
              "dec", "dec_conf", "dec_probs", "dec_cost", "dec_call_id", "model", "dec_model",
              "ac_text"]
    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)


def rescore() -> tuple[list[dict], set[str], int]:
    """Re-score the saved outputs against the CURRENT labels. No LLM calls, no cost.

    Only `human` and `unsure` change; every model answer is read back as it was.
    Models missing from an older CSV are looked up in llm_call by call id."""
    with LABELS.open() as f:
        labels = {l["acceptance_criterion_id"]: l for l in csv.DictReader(f)}
    with OUT_CSV.open() as f:
        results = list(csv.DictReader(f))
    which = {name for name, key in (("claude", "llm"), ("decisions", "dec"))
             if any(r.get(key) for r in results)}
    for r in results:
        r.update(human=labels[r["ac_id"]]["label"], unsure=labels[r["ac_id"]]["unsure"],
                 run=int(r["run"]))
        for key in ("cost", "dec_cost"):
            r[key] = Decimal(r[key]) if r.get(key) else Decimal(0)
        for key in ("call_id", "dec_call_id"):
            r[key] = int(r[key]) if r.get(key) else None
    for name, id_key, model_key in (("claude", "call_id", "model"),
                                    ("decisions", "dec_call_id", "dec_model")):
        if name in which and not results[0].get(model_key):
            with get_engine().connect() as conn:
                model = conn.execute(text("SELECT model FROM llm_call WHERE id = :i"),
                                     {"i": results[0][id_key]}).scalar_one()
            for r in results:
                r[model_key] = model
    return results, which, max(r["run"] for r in results)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--classifier", choices=["claude", "decisions", "both"], default="claude")
    parser.add_argument("--repeat", type=int, default=1, help="runs per AC, same input each time")
    parser.add_argument("--model", help="Claude model")
    parser.add_argument("--effort", help="Claude effort")
    parser.add_argument("--rule-only", action="store_true", help="skip the LLMs (no cost)")
    parser.add_argument("--rescore", action="store_true",
                        help="re-score the saved outputs against the current labels (no cost)")
    args = parser.parse_args()
    if args.rescore:
        results, which, repeat = rescore()
        OUT_MD.write_text(report(results, which, repeat))
        write_outputs(results)
        print(f"Re-scored {len(results)} saved answers; wrote {OUT_MD.relative_to(ROOT)}")
        return
    llm_options = {k: v for k, v in (("model", args.model), ("effort", args.effort)) if v}
    which = (set() if args.rule_only else
             {"claude", "decisions"} if args.classifier == "both" else {args.classifier})
    repeat = 1 if args.rule_only else args.repeat

    cases = load_cases()
    results = []
    for run in range(1, repeat + 1):
        for case in cases:
            r = run_case(case, run, which, llm_options)
            results.append(r)
            print(f"run {run} {case['ac_id']}: you={case['human']} rule={r['rule']}"
                  + (f" claude={r['llm']}" if "claude" in which else "")
                  + (f" decisions={r['dec']} ({r['dec_probs']})" if "decisions" in which else ""))
    OUT_MD.write_text(report(results, which, repeat))
    if which:
        write_outputs(results)
    print(f"\nWrote {OUT_MD.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
