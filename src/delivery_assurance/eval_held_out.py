"""The held-out check of the AC classifier (W8-02): `uv run eval-held-out`.

The classifier prompt was tuned on the 15 criteria labelled in W3-02, so its score there says how
well it was tuned. This checks it on 15 criteria the tuning never saw: AI-written ones from the first
W5-02 run on 2026-12-08, made after the prompt's last tuned version (v6) and never reviewed.

    uv run eval-held-out --label     # a person labels the 15, one at a time; stop and resume freely
    uv run eval-held-out             # then: rate each 3 times and compare (paid, about $0.27 on Sonnet)

The order matters. Labels come first, and the model isn't run until every case has one, so nobody
can label with the new ratings in view. eval/labels/held_out_cases.csv is the frozen sample: the 27
criteria of runs 90 to 98, ordered by md5 of their ID, at most two per original criterion.
"""

import argparse
import csv
import textwrap
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timezone
from pathlib import Path

from delivery_assurance.ac_classifier import EST_COST, PROMPT_VERSION, TASK, classify_ac
from delivery_assurance.ac_rule import classify_by_rule
from delivery_assurance.golden import ROOT
from delivery_assurance.llm import LLMRefusal, MalformedOutput, eval_run, model_for

CASES = ROOT / "eval" / "labels" / "held_out_cases.csv"
LABELS = ROOT / "eval" / "labels" / "held_out_labels.csv"
RESULTS = ROOT / "eval" / "results"
FIELDS = ["case", "label", "reason", "unsure"]
KEYS = {"t": "TESTABLE", "a": "AMBIGUOUS", "i": "INCOMPLETE"}
REPEAT = 3


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def label_all(cases: list[dict], path: Path = LABELS, ask=input) -> int:
    """Ask for each case that has no label yet, saving after every answer. Returns how many are left."""
    done = {r["case"] for r in read(path)}
    todo = [c for c in cases if c["case"] not in done]
    if not todo:
        return 0
    print("Can a tester observe pass or fail without guessing what the criterion means?\n"
          "  t  TESTABLE    every outcome that matters can be observed\n"
          "  a  AMBIGUOUS   the test can be run, but two testers could disagree on the verdict\n"
          "  i  INCOMPLETE  the test can't be set up: an action, input or outcome is missing\n"
          "If both a and i apply, answer i.\n"
          "Add ? if unsure (a?). q stops; your answers are kept. Rules: eval/labels/LABELING_GUIDE.md")
    for n, c in enumerate(todo, start=len(done) + 1):
        print(f"\n--- {n} of {len(cases)} ---")
        for name in ("requirement", "criterion"):
            print(textwrap.fill(f"{name.capitalize()}: {c[name]}", 96, subsequent_indent="  "))
        while (answer := ask("t / a / i: ").strip().lower()) != "q" and answer.rstrip("?") not in KEYS:
            print("Type t, a, i or q.")
        if answer == "q":
            return len(cases) - n + 1
        reason = ask("Which words decided it? ").strip()
        new = not path.exists() or path.stat().st_size == 0
        with path.open("a", newline="") as f:
            w = csv.DictWriter(f, FIELDS)
            if new:
                w.writeheader()
            w.writerow({"case": c["case"], "label": KEYS[answer.rstrip("?")], "reason": reason,
                        "unsure": "yes" if answer.endswith("?") else ""})
    return 0


def result_files(model: str) -> tuple[Path, Path]:
    """The report, and every rating (so a new report needs no new calls). One pair per model,
    so scoring a new model never overwrites the last one's evidence."""
    name = f"held-out-{model.removeprefix('claude-')}"
    return RESULTS / f"{name}.md", RESULTS / f"{name}-outputs.csv"


def rate(case: dict) -> tuple[str, str, float, int]:
    """(label, every reason, cost, llm_call id). The first reason alone can be about what is clear."""
    try:
        answer, call = classify_ac(case["criterion"], case["requirement"])
        return answer.label, " ".join(answer.reasons), float(call.cost_usd or 0), call.call_id
    except (MalformedOutput, LLMRefusal) as e:      # counts as a disagreement
        return type(e).__name__, " ".join(str(e).split())[:200], float(e.result.cost_usd or 0), e.result.call_id


def report(cases: list[dict], labels: dict[str, dict], rated: dict[str, list[tuple]], model: str) -> str:
    human = {c["case"]: labels[c["case"]]["label"] for c in cases}
    n = len(cases)
    runs = [(k, r) for k, rs in rated.items() for r in rs]
    hits = sum(r[0] == human[k] for k, r in runs)
    # Two cheap rivals. The rule only knows TESTABLE and AMBIGUOUS; "always" knows your commonest label.
    rule = sum(classify_by_rule(c["criterion"]).label == human[c["case"]] for c in cases)
    common, always = Counter(human.values()).most_common(1)[0]
    two_way = sum(r[0] in KEYS.values() and (r[0] == "TESTABLE") == (human[k] == "TESTABLE") for k, r in runs)
    raw = result_files(model)[1].name
    names = [*KEYS.values(), *sorted({r[0] for _, r in runs} - set(KEYS.values()))]
    table = Counter((human[k], r[0]) for k, r in runs)
    lines = ["# Held-out check of the AC classifier (W8-02)", "",
             f"{n} AI-written criteria the prompt was never tuned on, labelled by a person before the model "
             f"rated them. `{PROMPT_VERSION}` on {model}, {len(runs) // n} runs each.", "",
             "| | Agreement with the labels |", "|---|---|",
             f"| Classifier, exact label | {hits}/{len(runs)} ({hits / len(runs):.0%}) |",
             f"| Classifier, testable or not | {two_way}/{len(runs)} ({two_way / len(runs):.0%}) |",
             f"| Vague-word rule, exact label | {rule}/{n} ({rule / n:.0%}) |",
             f"| Always answering {common} | {always}/{n} ({always / n:.0%}) |", "",
             "## Labels against ratings", "", "| label \\ rating | " + " | ".join(names) + " |",
             "|---" * (len(names) + 1) + "|"]
    lines += [f"| {h} | " + " | ".join(str(table[h, m]) for m in names) + " |" for h in KEYS.values()]
    lines += ["", "## Disagreements", ""]
    off = [c for c in cases if any(r[0] != human[c["case"]] for r in rated[c["case"]])]
    for c in off:
        row = labels[c["case"]]
        lines += [f"- **{c['case']}** (from {c['source_ac']}): labelled {row['label']}"
                  f"{' (unsure)' if row['unsure'] else ''}, rated {', '.join(r[0] for r in rated[c['case']])}",
                  f"  - {c['criterion']}", f"  - Label: {row['reason'] or 'no reason given'}",
                  f"  - Rating: {next(r[1] for r in rated[c['case']] if r[0] != row['label'])}"]
    lines += [] if off else ["None."]
    placeholders = sum("<" in c["criterion"] for c in cases)
    requirement, most = Counter(c["requirement"] for c in cases).most_common(1)[0]
    lines += ["", "## Limits", "",
              f"- {n} criteria from {len({c['source_ac'] for c in cases})} originals, one person's labels.",
              "- They are AI-written. The dataset's own criteria are five templates, all seen in tuning.",
              f"- {placeholders} of {n} contain a `<placeholder>`, which may be easier to spot than unclear wording.",
              f"- {most} of {n} come from one requirement: {requirement.partition(':')[0]}.",
              "- They come from runs 90 to 98. [ac-generation.md](ac-generation.md) shows a later run, 112 to 120.",
              "- Opus 5.5 with the v6 prompt had already rated 12 of the 15 sampled criteria. Those ratings were in "
              "the database when the labels were made. The other 3 were blocked drafts, never rated.",
              f"- Every rating, with its llm_call id: [{raw}]({raw}).",
              f"- Cost: ${sum(r[2] for _, r in runs):.4f}."]
    return "\n".join(lines) + "\n"


def main() -> None:
    from dotenv import load_dotenv

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--label", action="store_true", help="label the cases (free)")
    a = ap.parse_args()
    cases = read(CASES)
    if a.label:
        left = label_all(cases)
        print(f"\n{left} left. Run the same command to go on." if left else
              f"\nAll {len(cases)} labelled: {LABELS.relative_to(ROOT)}")
        return
    labels = {r["case"]: r for r in read(LABELS)}
    if missing := [c["case"] for c in cases if c["case"] not in labels]:
        ap.error(f"{len(missing)} of {len(cases)} cases have no label yet: run with --label first")
    if bad := [k for k, r in labels.items() if r["label"] not in KEYS.values()]:
        ap.error(f"not a label in {LABELS.name}: {', '.join(bad)}. Use {', '.join(KEYS.values())}")
    load_dotenv()
    model = model_for(TASK)
    out, raw = result_files(model)
    print(f"{len(cases) * REPEAT} calls on {model}, about "
          f"${len(cases) * REPEAT * EST_COST:.2f} at Sonnet 5.6 prices")
    jobs = [c for c in cases for _ in range(REPEAT)]
    tag = f"held-out@{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
    with eval_run(tag), ThreadPoolExecutor(6) as pool:      # a thread doesn't inherit eval_run by itself
        got = [f.result() for f in [pool.submit(copy_context().run, rate, c) for c in jobs]]
    with raw.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case", "run", "human", "rating", "reasons", "cost_usd", "call_id"])
        w.writerows([c["case"], i % REPEAT + 1, labels[c["case"]]["label"], *g]
                    for i, (c, g) in enumerate(zip(jobs, got)))
    rated = {c["case"]: got[i * REPEAT:(i + 1) * REPEAT] for i, c in enumerate(cases)}
    out.write_text(report(cases, labels, rated, model))
    print(f"Wrote {out.name} and {raw.name} in {out.parent.relative_to(ROOT)}, logged as {tag}")


if __name__ == "__main__":
    main()
