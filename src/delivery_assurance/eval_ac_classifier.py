"""Compare the AC classifier and the vague-word rule with your labels: `uv run eval-ac-classifier`.

W3-03 "done when": agreement rate plus a list of disagreements. Runs every
labeled AC in eval/labels/ac_labels.csv through
  - the rule (free, deterministic), and
  - the Claude classifier (one paid call per AC; 15 ACs ~ $0.60 on Opus 5.5).

Writes eval/results/ac-classifier.md (summary, read this) and
eval/results/ac-classifier-outputs.csv (every answer, incl. rewrites).
Options: --model, --effort (default from .env), --rule-only (no LLM calls).
"""

import argparse
import csv
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

from delivery_assurance.ac_classifier import PROMPT_VERSION, MalformedOutput, classify_ac
from delivery_assurance.ac_rule import classify_by_rule
from delivery_assurance.db import get_engine

ROOT = Path(__file__).parents[2]
LABELS = ROOT / "eval" / "labels" / "ac_labels.csv"
OUT_MD = ROOT / "eval" / "results" / "ac-classifier.md"
OUT_CSV = ROOT / "eval" / "results" / "ac-classifier-outputs.csv"
LABEL_ORDER = ["TESTABLE", "AMBIGUOUS", "INCOMPLETE", "MALFORMED"]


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


def run_case(case: dict, use_llm: bool, llm_options: dict) -> dict:
    rule = classify_by_rule(case["ac_text"])
    out = {**case, "rule": rule.label, "rule_terms": ", ".join(rule.matched)}
    if not use_llm:
        return out
    try:
        answer, result = classify_ac(case["ac_text"], case["req_text"], **llm_options)
        out.update(llm=answer.label, confidence=answer.confidence,
                   reasons=" | ".join(answer.reasons), rewrite=answer.suggested_rewrite,
                   cost=result.cost_usd or Decimal(0), call_id=result.call_id, model=result.model)
    except MalformedOutput as e:
        out.update(llm="MALFORMED", confidence="", reasons=str(e.error)[:200], rewrite="",
                   cost=e.result.cost_usd or Decimal(0), call_id=e.result.call_id,
                   model=e.result.model)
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


def consistency(results: list[dict]) -> list[str]:
    """Identical AC text should get identical labels. Lists any text that didn't."""
    by_text = defaultdict(set)
    for r in results:
        by_text[r["ac_text"]].add(r["llm"])
    split = [(t, labels) for t, labels in by_text.items() if len(labels) > 1]
    if not split:
        return [f"All {len(by_text)} distinct AC texts got the same label every time they appeared."]
    return [f"- {sorted(labels)}: {t}" for t, labels in split]


def disagreements(results: list[dict], key: str) -> list[str]:
    rows = [r for r in results if r[key] != r["human"]]
    if not rows:
        return ["None."]
    lines = ["| AC | you | " + key + " | why (" + key + ") |", "|---|---|---|---|"]
    for r in rows:
        why = r["reasons"] if key == "llm" else (f"vague: {r['rule_terms']}" if r["rule_terms"]
                                                 else "no vague term")
        lines.append(f"| {r['ac_id']} | {r['human']}{' (unsure)' if r['unsure'] else ''} "
                     f"| {r[key]} | {why.replace('|', '/')} |")
    return lines


def report(results: list[dict], use_llm: bool) -> str:
    lines = ["# AC classifier vs your labels (W3-03)", "",
             f"{len(results)} hand-labeled ACs from `eval/labels/ac_labels.csv`. "
             "They are 5 distinct texts, 3 times each, so agreement moves in steps of 3.", "",
             "## Agreement", "", "| Classifier | Agreement with you |", "|---|---|",
             f"| Vague-word rule | {agreement(results, 'rule')} |"]
    if use_llm:
        cost = sum(r["cost"] for r in results)
        lines += [f"| Claude (`{PROMPT_VERSION}`, {results[0]['model']}) | {agreement(results, 'llm')} |",
                  "", f"Claude cost for this run: ${cost:.4f}, logged in `llm_call` "
                  f"(ids {min(r['call_id'] for r in results)}–{max(r['call_id'] for r in results)})."]
    lines += ["", "## Confusion: vague-word rule", "", *confusion(results, "rule")]
    if use_llm:
        lines += ["", "## Confusion: Claude", "", *confusion(results, "llm"),
                  "", "## Consistency on identical AC text (Claude; each copy has its own parent requirement)", "", *consistency(results),
                  "", "## Disagreements: Claude", "", *disagreements(results, "llm")]
    lines += ["", "## Disagreements: vague-word rule", "", *disagreements(results, "rule"),
              "", "## Caveats", "",
              "- No labeled AC is `INCOMPLETE`, so agreement on that label isn't measured.",
              "- The reasons for patterns 1 and 4 in the labels were drafted by Claude (see the "
              "labeling guide), so Claude agreeing on those is not independent evidence.",
              "- 5 distinct texts is a smoke test, not a benchmark.", ""]
    return "\n".join(lines)


def write_outputs(results: list[dict]) -> None:
    fields = ["ac_id", "req_id", "human", "unsure", "rule", "rule_terms", "llm", "confidence",
              "reasons", "rewrite", "cost", "call_id", "ac_text"]
    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model")
    parser.add_argument("--effort")
    parser.add_argument("--rule-only", action="store_true", help="skip the LLM (no cost)")
    args = parser.parse_args()
    llm_options = {k: v for k, v in (("model", args.model), ("effort", args.effort)) if v}

    cases = load_cases()
    results = []
    for case in cases:
        results.append(run_case(case, not args.rule_only, llm_options))
        print(f"{case['ac_id']}: you={case['human']} rule={results[-1]['rule']}"
              + ("" if args.rule_only else f" claude={results[-1]['llm']}"))
    OUT_MD.write_text(report(results, not args.rule_only))
    if not args.rule_only:
        write_outputs(results)
    print(f"\nWrote {OUT_MD.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
