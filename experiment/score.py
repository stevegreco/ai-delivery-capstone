"""Scores the existing tests on a set of changes, in two ways.

    uv run python experiment/score.py experiment/practice

    tests only   method 1 of the experiment: run the existing tests and do nothing else
    full rules   the same tests, plus small bugs and the full rules, with every promise at risk.
                 This checks that the parts work together. It is not one of the three methods

Every verdict is final before the first answer is read.
"""

import sys
import time
from collections.abc import Mapping
from pathlib import Path

import prove
from delivery_assurance.change_check.check import Checked, check_change
from delivery_assurance.change_check.rules import Verdict

METHODS = {"tests only": "tests_only", "full rules": "full"}


def check_all(changes: Path) -> dict[str, Checked]:
    return {folder.name: check_change(prove.EXPERIMENT.parent, prove.SERVICE.rstrip("/"),
                                      folder / "change.patch", prove.EXPERIMENT / "tests",
                                      prove.PROMISES)
            for folder in sorted(changes.iterdir()) if folder.is_dir()}


def count(verdicts: Mapping[str, Verdict], groups: Mapping[str, str]) -> list[str]:
    """What the plan measures, as counts."""
    bugs = [verdicts[id] for id, group in groups.items() if group != "good"]
    good = [verdicts[id] for id, group in groups.items() if group == "good"]
    return [f"bugs caught (NOT READY)       {bugs.count(Verdict.NOT_READY)} of {len(bugs)}",
            f"bugs missed (READY)           {bugs.count(Verdict.READY)} of {len(bugs)}",
            f"false alarms (NOT READY)      {good.count(Verdict.NOT_READY)} of {len(good)}",
            f"good changes passed (READY)   {good.count(Verdict.READY)} of {len(good)}",
            f"CAN'T TELL                    {bugs.count(Verdict.CANT_TELL)} bugs, "
            f"{good.count(Verdict.CANT_TELL)} good changes"]


def main(folder: Path) -> None:
    started = time.monotonic()
    checked = check_all(folder / "changes")
    seconds = time.monotonic() - started
    groups = {change.id: change.group for change in prove.load(folder)}

    for method, field in METHODS.items():
        print(f"\n{method.upper()}")
        for id, result in checked.items():
            decision = getattr(result, field)
            print(f"{id}  {groups[id]:<6}  {decision.verdict:<10}  {decision.reasons[0]}")
            for reason in decision.reasons[1:]:
                print(f"{'':25}{reason}")
        print(*count({id: getattr(r, field).verdict for id, r in checked.items()}, groups), sep="\n")
    broken = sum(len(result.copies) for result in checked.values())
    print(f"\n{len(checked)} changes, {broken} small bugs, {seconds:.0f} seconds")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python experiment/score.py <folder with changes/ and answers/>")
    main(Path(sys.argv[1]))
