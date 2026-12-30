"""Runs all three methods on a set of changes and scores them. PAID: it calls the model.

    uv run python experiment/compare.py experiment/practice --name r-04-round-1 --repeats 3

    tests only   run the existing tests and do nothing else
    AI review    one prompt, and nothing is run
    assistant    AI names promises and writes tests, and the rules decide

Results go to <folder>/results/<name>.json as they come in, so a run that stops can be started again
with the same name. Every verdict is final before the first answer is read.
"""

import argparse
import json
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from threading import Lock

import prove
from delivery_assurance.change_check.assistant import assist
from delivery_assurance.change_check.brief import read_brief
from delivery_assurance.change_check.check import before_and_after, check_with_tests_only
from delivery_assurance.change_check.model import Model
from delivery_assurance.change_check.prompts import EFFORT, MODEL
from delivery_assurance.change_check.review import review
from delivery_assurance.change_check.rules import Verdict
from delivery_assurance.llm import trace
from score import count

METHODS = ("tests only", "AI review", "assistant")
CHANGES_AT_ONCE = 3  # each one also starts several containers


def run_method(method: str, change: Path, experiment: Path = prove.EXPERIMENT,
               new_model: Callable[[], Model] = Model) -> dict:
    """One method on one change, as plain data. change holds a patch and a description, no answer."""
    model, started = new_model(), time.monotonic()
    tests, more = experiment / "tests", {}
    if method == "AI review":
        brief = read_brief(experiment / "refunds", tests, experiment / "PROMISES.md", change, prove.PROMISES)
        with trace("change-review"):
            reviewed = review(brief, model)
        decision, more = reviewed.decision, {"broken_promises": list(reviewed.broken_promises)}
    else:
        with before_and_after(experiment.parent, prove.SERVICE.rstrip("/"),
                              change / "change.patch") as (before, after):
            if method == "tests only":
                decision = check_with_tests_only(before, after, tests)
            else:
                brief = read_brief(before, tests, experiment / "PROMISES.md", change, prove.PROMISES)
                with trace("change-assistant"):
                    assisted = assist(brief, before, after, tests, model)
                decision = assisted.decision
                more = {"at_risk": dict(assisted.at_risk), "retried": assisted.retried,
                        "tests": [{"promise": t.promise, "code": t.code} for t in assisted.tests],
                        "thrown_out": [{"promise": o.test.promise, "why": o.why, "code": o.test.code}
                                       for o in assisted.thrown_out]}
    return {"verdict": decision.verdict, "reasons": list(decision.reasons), **more,
            "calls": len(model.calls), "cost_usd": None if model.cost_usd is None else str(model.cost_usd),
            "input_tokens": sum(c.input_tokens + c.cache_read_tokens + c.cache_write_tokens
                                for c in model.calls),
            "output_tokens": sum(c.output_tokens for c in model.calls),
            "seconds": round(time.monotonic() - started, 1)}


def run_all(changes: Path, file: Path, repeats: int) -> dict:
    """Everything that isn't in the file yet. The existing tests always say the same, so they run once."""
    saved = json.loads(file.read_text()) if file.exists() else {"model": MODEL, "effort": EFFORT, "runs": []}
    if (saved["model"], saved["effort"]) != (MODEL, EFFORT):
        raise SystemExit(f"{file} holds results of another model. Use a new name.")
    done = {(r["method"], r["change"], r["repeat"]) for r in saved["runs"]}
    todo = [(method, folder, repeat) for repeat in range(1, repeats + 1)
            for folder in sorted(changes.iterdir()) if folder.is_dir()
            for method in METHODS if method != "tests only" or repeat == 1]
    lock = Lock()

    def run(job: tuple[str, Path, int]) -> None:
        method, folder, repeat = job
        if (method, folder.name, repeat) in done:
            return
        result = run_method(method, folder)
        with lock:
            saved["runs"].append({"method": method, "change": folder.name, "repeat": repeat, **result})
            saved["runs"].sort(key=lambda r: (METHODS.index(r["method"]), r["repeat"], r["change"]))
            file.write_text(json.dumps(saved, indent=1) + "\n")
            print(f"{method}, {folder.name}, repeat {repeat}: done", flush=True)

    file.parent.mkdir(exist_ok=True)
    with ThreadPoolExecutor(CHANGES_AT_ONCE) as pool:
        list(pool.map(run, todo))
    return saved


def report(saved: dict, answers: dict[str, prove.Change]) -> str:
    lines = [f"{saved['model']}, effort {saved['effort']}"]
    for method in METHODS:
        runs = [r for r in saved["runs"] if r["method"] == method]
        for repeat in sorted({r["repeat"] for r in runs}):
            rows = [r for r in runs if r["repeat"] == repeat]
            lines += ["", f"{method.upper()}, repeat {repeat}"]
            for row in rows:
                answer = answers[row["change"]]
                lines.append(f"{answer.id}  {answer.group:<6}  {row['verdict']:<10}  {row['reasons'][0]}")
                if method == "assistant" and answer.group != "good":
                    if missed := set(answer.promises) - row["at_risk"].keys():
                        lines.append(f"{'':25}it didn't name {', '.join(sorted(missed))}")
            lines += count({r["change"]: Verdict(r["verdict"]) for r in rows},
                           {r["change"]: answers[r["change"]].group for r in rows})
        if any(r["calls"] for r in runs):
            cost = sum(Decimal(r["cost_usd"]) for r in runs)
            each = len(runs)
            lines.append(f"\nper change: ${cost / each:.4f}, {sum(r['input_tokens'] for r in runs) // each:,} "
                         f"tokens in, {sum(r['output_tokens'] for r in runs) // each:,} out, "
                         f"{sum(r['seconds'] for r in runs) / each:.0f} seconds. All {each}: ${cost:.3f}")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Paid: runs all three methods on a set of changes.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--name", required=True)
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    results = args.folder / "results" / f"{args.name}.json"
    saved = run_all(args.folder / "changes", results, args.repeats)
    text = report(saved, {change.id: change for change in prove.load(args.folder)})
    results.with_suffix(".txt").write_text(text + "\n")
    print(text)
