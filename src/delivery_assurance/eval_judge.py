"""Which model can be trusted as the judge? (W6-03): `uv run eval-judge`.

    uv run eval-judge --model claude-haiku-5-5 --repeat 3
    uv run eval-judge --report            # rebuild the report; free

Runs the test judge on 36 frozen cases (eval/labels/judge_cases.json) and compares it with the
labels in eval/labels/judge_labels.csv. 12 of the cases carry a planted error, so for those the
right answer is known without anyone's opinion.

Two errors, never averaged into one score, because they cost different things:
  missed       a bad test the judge called SUPPORTED: it reaches the reviewer looking fine
  false alarm  a good test the judge flagged: it wastes the reviewer's time

PARTIAL and UNSUPPORTED both flag a test in the app, so they count as the same answer here.

Writes eval/judge_runs/<label>.json and eval/results/judge-comparison.md.
"""

import argparse
import csv
import json
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timezone
from decimal import Decimal

from delivery_assurance.golden import ROOT
from delivery_assurance.grounding import Judgement
from delivery_assurance.llm import complete, default_model, eval_run
from delivery_assurance.llm.claude import PRICES_PER_MTOK
from delivery_assurance.test_generation import JUDGE_INSTRUCTIONS, JUDGE_VERSION

CASES = ROOT / "eval" / "labels" / "judge_cases.json"
LABELS = ROOT / "eval" / "labels" / "judge_labels.csv"
RUNS = ROOT / "eval" / "judge_runs"
OUT_MD = ROOT / "eval" / "results" / "judge-comparison.md"
BATCH = 4       # tests per call, about what one AC's draft sends
WORKERS = 9
OPUS_COST_PER_REPEAT = Decimal("0.35")  # 9 calls at $0.0335 (Opus 5.5 average), plus margin
ASK_ABOVE = Decimal("1.50")


# A candidate, not used by the app. It spells out the rules Haiku broke with v1: placeholders,
# plain success codes, and outcomes that follow from a rule without being quoted from it.
_V1_PLACEHOLDER = """\
An outcome written as a <placeholder> claims nothing: ignore it. A status code is
supported only if a passage says when that code applies, or it is the plain success
of the operation. A code merely listed for an endpoint does not show it is returned
in this situation.
"""
_V2_RULES = """\
Apply these rules in order:
1. Remove every outcome written as a <placeholder>. It claims nothing. If nothing
   else is left, the verdict is SUPPORTED, even if the passages are silent.
2. A success code (200, 201) is SUPPORTED when the test expects the operation to
   succeed and the endpoint lists that code. Any other code needs a passage that says
   when it applies.
3. An outcome is supported if a passage states it or a stated rule implies it. "X is
   required before Y" implies that Y does not happen without X, and that Y goes ahead
   once X succeeds. The passage need not use the same words.
4. An added fact that no passage states or implies is not supported: a number, limit,
   time, field, message or extra effect. Nor is anything that contradicts a passage.
"""
assert _V1_PLACEHOLDER in JUDGE_INSTRUCTIONS
PROMPTS = {"v1": (JUDGE_VERSION, JUDGE_INSTRUCTIONS),
           "v2": ("test-oracle-judge@v2", JUDGE_INSTRUCTIONS.replace(_V1_PLACEHOLDER, _V2_RULES))}


def batch_input(cases: list[dict]) -> str:
    """The same layout as grounding.judge_input."""
    parts = []
    for n, c in enumerate(cases, start=1):
        passages = "\n".join(f"  [{i}] {p['id']}: {p['text']}" for i, p in enumerate(c["passages"], 1))
        parts.append(f"Claim {n}: {c['claim']}\nCited passages:\n{passages}")
    return "\n\n".join(parts)


def judge_batch(cases: list[dict], repeat: int, prompt: str, options: dict) -> tuple[list[dict], dict]:
    r = complete(*PROMPTS[prompt], batch_input(cases),
                 output_schema=Judgement.model_json_schema(), **options)
    given = {v.claim: v for v in Judgement.model_validate_json(r.text).verdicts}
    answers = [{"case": c["case"], "repeat": repeat,
                "verdict": given[n].verdict if n in given else "MISSING",
                "reason": given[n].reason if n in given else ""} for n, c in enumerate(cases, 1)]
    return answers, {"tokens_in": r.input_tokens + r.cache_read_tokens + r.cache_write_tokens,
                     "tokens_out": r.output_tokens, "cost": float(r.cost_usd or 0), "ms": r.latency_ms}


def run(options: dict, repeat: int, prompt: str, tag: str) -> tuple[list[dict], list[dict]]:
    cases = json.loads(CASES.read_text())
    batches = [cases[i:i + BATCH] for i in range(0, len(cases), BATCH)]
    with eval_run(tag), ThreadPoolExecutor(WORKERS) as pool:
        jobs = [pool.submit(copy_context().run, judge_batch, b, n, prompt, options)
                for n in range(1, repeat + 1) for b in batches]
        done = [j.result() for j in jobs]
    return [a for answers, _ in done for a in answers], [call for _, call in done]


def load_labels() -> dict[str, dict]:
    with LABELS.open() as f:
        return {r["case"]: r for r in csv.DictReader(f)}


def score(answers: list[dict], cases: list[dict], labels: dict[str, dict]) -> dict:
    """Counts of (wrong, total) over all repeats. A planted case is bad by construction,
    whatever its label says. CLEAR leaves out real cases the labeler called BORDERLINE."""
    planted = {c["case"]: c["planted"] for c in cases}
    s = {k: [0, 0] for k in ("missed_planted", "missed_real", "false_alarm", "false_alarm_clear")}

    def add(key: str, wrong: bool) -> None:
        s[key][0] += wrong
        s[key][1] += 1
    by_case: dict[str, set] = {}
    for a in answers:
        flagged, label = a["verdict"] != "SUPPORTED", labels[a["case"]]
        by_case.setdefault(a["case"], set()).add(flagged)
        if planted[a["case"]]:
            add("missed_planted", not flagged)
        elif label["label"] != "SUPPORTED":
            add("missed_real", not flagged)
        else:
            add("false_alarm", flagged)
            if label["confidence"] == "CLEAR":
                add("false_alarm_clear", flagged)
    return {**s, "changed": sum(len(v) > 1 for v in by_case.values()), "cases": len(by_case)}


def rate(pair: list[int]) -> str:
    return f"{pair[0]}/{pair[1]} ({pair[0] / pair[1]:.0%})" if pair[1] else "n/a"


def render(runs: list[dict], cases: list[dict], labels: dict[str, dict]) -> str:
    real = [labels[c["case"]] for c in cases if not c["planted"]]
    good = sum(r["label"] == "SUPPORTED" for r in real)
    lines = ["# Judge comparison (W6-03)", "",
             "Generated by `uv run eval-judge --report`. The judge reads a drafted test and says whether its "
             "expected result is supported by the sources it cites.", "",
             f"{len(cases)} cases: {len(cases) - len(real)} with a planted error, and {len(real)} real tests "
             f"labeled {good} good and {len(real) - good} bad. Labeled by a Claude subagent with no project "
             "context, at Steve's request; not reviewed by a person.", "",
             "| Judge | Planted errors missed | Real bad tests missed | Good tests flagged "
             "| ...of the clear-cut ones | Verdict changed between repeats | Cost per 100 tests "
             "| Output tokens per test | Median time per call |", "|---" * 9 + "|"]
    for r in runs:
        s, calls = score(r["answers"], cases, labels), r["calls"]
        n = len(r["answers"])
        lines.append(
            f"| {r['name']} | {rate(s['missed_planted'])} | {rate(s['missed_real'])} | {rate(s['false_alarm'])} "
            f"| {rate(s['false_alarm_clear'])} | {s['changed']} of {s['cases']} "
            f"| ${100 * sum(c['cost'] for c in calls) / n:.3f} | {sum(c['tokens_out'] for c in calls) / n:,.0f} "
            f"| {statistics.median(c['ms'] for c in calls) / 1000:.1f} s |")
    lines += ["", "## Cases a judge got wrong in most repeats", ""]
    for r in runs:
        for c in cases:
            label = labels[c["case"]]
            bad = bool(c["planted"]) or label["label"] != "SUPPORTED"
            mine = [a for a in r["answers"] if a["case"] == c["case"]]
            wrong = [a for a in mine if (a["verdict"] != "SUPPORTED") != bad]
            if 2 * len(wrong) > len(mine):
                key = f"planted: {c['what_is_wrong']}" if c["planted"] else (
                    f"labeled {label['label']}, {label['confidence']}: {label['reason']}")
                lines.append(f"- **{r['name']}, {c['case']}:** said {wrong[0]['verdict']}. {wrong[0]['reason']} "
                             f"({key})")
    lines += ["", "## Limits", "",
              "- The labeler is a Claude Opus model, so on the real tests an Opus judge may agree with it for "
              "shared reasons. The planted errors don't have this problem.",
              "- Repeats show stability. There are still only 36 separate cases, all from the reference project.",
              "- The v2 prompt was written after reading Haiku's v1 mistakes, some of them on these same tests. "
              "Its score is not held-out evidence.",
              "- Claude wrote the planted errors, and real mistakes may be harder to spot."]
    return "\n".join(lines) + "\n"


def write_report() -> None:
    cases, labels = json.loads(CASES.read_text()), load_labels()
    runs = sorted((json.loads(p.read_text()) for p in RUNS.glob("*.json")), key=lambda r: r["tag"].split("@")[-1])
    OUT_MD.write_text(render(runs, cases, labels))
    print(f"Wrote {OUT_MD.relative_to(ROOT)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model")
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--prompt", choices=list(PROMPTS), default="v1")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--yes", action="store_true", help=f"go ahead above ${ASK_ABOVE}")
    ap.add_argument("--report", action="store_true", help="only rebuild the report; no cost")
    a = ap.parse_args()
    if a.report:
        return write_report()
    model = a.model or default_model()
    if model not in PRICES_PER_MTOK:
        sys.exit(f"no price known for {model}")
    cost = OPUS_COST_PER_REPEAT * a.repeat * PRICES_PER_MTOK[model][1] / 20
    print(f"{model} ({a.effort}), {a.repeat} repeat(s): about ${cost:.2f} or less.")
    if cost > ASK_ABOVE and not a.yes:
        sys.exit("Re-run with --yes to spend that.")
    name = f"{model.removeprefix('claude-')} ({a.effort}), {a.prompt}"
    tag = f"judge {name}@{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
    answers, calls = run({"model": model, "effort": a.effort}, a.repeat, a.prompt, tag)
    RUNS.mkdir(parents=True, exist_ok=True)
    file = f"{model.removeprefix('claude-')}_{a.effort}_{a.prompt}.json"
    (RUNS / file).write_text(json.dumps(
        {"tag": tag, "name": name, "prompt": PROMPTS[a.prompt][0], "answers": answers, "calls": calls},
        indent=1, ensure_ascii=False) + "\n")
    print(f"{name}: spent ${sum(c['cost'] for c in calls):.4f}")


if __name__ == "__main__":
    main()
