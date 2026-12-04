"""Classifier playground: the schema, the validator, the rule, and the last real run.
Free unless you pass --live.

    uv run python learn/play/classifier.py --schema            # the JSON Schema Claude is held to
    uv run python learn/play/classifier.py --malformed         # five bad replies, and why each is rejected
    uv run python learn/play/classifier.py --run               # the W3-03 run, per AC text, with confidence
    uv run python learn/play/classifier.py --rule "The page loads fast." "The page loads in 2 s."
    uv run python learn/play/classifier.py --live "AC text" "Requirement text" --repeat 3
        # PAID: --repeat real calls on Opus 5.5 at medium effort, about $0.015 each

Uses the project's own ac_classifier.py (same schema, same parse()) and ac_rule.py.
--run reads eval/results/ac-classifier-outputs.csv, written by `uv run eval-ac-classifier`.
"""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from delivery_assurance.ac_classifier import MalformedOutput, classify_ac, output_schema, parse
from delivery_assurance.ac_rule import classify_by_rule
from delivery_assurance.llm import LLMResult

RUN = Path(__file__).parents[2] / "eval" / "results" / "ac-classifier-outputs.csv"
GOOD = {"label": "AMBIGUOUS", "reasons": ['"fast" has no threshold'],
        "suggested_rewrite": "Given ..., then the response arrives within <max ms>.",
        "confidence": "high"}
BAD = [
    ("prose instead of JSON", "The AC is ambiguous because 'fast' is vague."),
    ("a label outside the list", json.dumps({**GOOD, "label": "MOSTLY_TESTABLE"})),
    ("no reasons", json.dumps({**GOOD, "reasons": []})),
    ("an extra field", json.dumps({**GOOD, "severity": "major"})),
    ("a missing field", json.dumps({k: v for k, v in GOOD.items() if k != "confidence"})),
]


def as_result(text: str) -> LLMResult:
    """A stand-in for a logged call, so parse() sees exactly what it sees in production."""
    return LLMResult(text=text, model="(playground)", stop_reason="end_turn", input_tokens=0,
                     output_tokens=0, cache_read_tokens=0, cache_write_tokens=0, latency_ms=0,
                     cost_usd=None, prompt_version="(playground)", prompt_hash="", call_id=0)


def show_malformed() -> None:
    print(f"\nA valid reply parses:\n  {parse(as_result(json.dumps(GOOD)))!r}\n")
    for name, text in BAD:
        try:
            parse(as_result(text))
            print(f"  ACCEPTED (unexpected): {name}")
        except MalformedOutput as e:
            first = e.error.errors()[0]
            where = ".".join(str(p) for p in first["loc"]) or "(whole reply)"
            print(f"  REJECTED  {name:<26} {where}: {first['msg']}")
    print()


def show_run() -> None:
    rows = list(csv.DictReader(RUN.open()))
    agree = sum(r["llm"] == r["human"] for r in rows)
    print(f"\nRun in {RUN.name}: Claude agrees with you on {agree}/{len(rows)}\n")
    by_text = defaultdict(list)
    for r in rows:
        by_text[r["ac_text"]].append(r)
    for text, rs in by_text.items():
        print(f"  you: {rs[0]['human']:<10} {text[:70]}…")
        for r in rs:
            mark = " " if r["llm"] == r["human"] else "✗"
            print(f"     {mark} {r['ac_id']}  claude {r['llm']:<10} confidence {r['confidence']}")
    print()


def show_rule(texts: list[str]) -> None:
    print()
    for t in texts:
        v = classify_by_rule(t)
        print(f"  {v.label:<10} vague terms: {', '.join(v.matched) or '-':<22} {t}")
    print()


def live(ac: str, req: str, repeat: int, effort: str | None) -> None:
    print(f"\n{repeat} paid call(s), about ${0.015 * repeat:.3f} in total.\n")
    for i in range(repeat):
        opts = {"effort": effort} if effort else {}
        try:
            answer, r = classify_ac(ac, req, **opts)
            print(f"  call {i + 1}: {answer.label:<10} confidence {answer.confidence:<6}"
                  f" ${r.cost_usd}  llm_call #{r.call_id}")
            for reason in answer.reasons:
                print(f"           - {reason}")
        except MalformedOutput as e:
            print(f"  call {i + 1}: MALFORMED  {e}")
    print()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--schema", action="store_true")
    ap.add_argument("--malformed", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--rule", nargs="+", metavar="AC_TEXT")
    ap.add_argument("--live", nargs=2, metavar=("AC_TEXT", "REQUIREMENT_TEXT"))
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--effort")
    a = ap.parse_args()
    if a.schema:
        print(json.dumps(output_schema(), indent=2))
    if a.malformed:
        show_malformed()
    if a.run:
        show_run()
    if a.rule:
        show_rule(a.rule)
    if a.live:
        live(*a.live, a.repeat, a.effort)
    if not any([a.schema, a.malformed, a.run, a.rule, a.live]):
        ap.print_help()


if __name__ == "__main__":
    main()
