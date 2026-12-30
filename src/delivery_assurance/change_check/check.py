"""Checks one change from start to finish: apply it, run the tests, break copies, decide."""

import os
import shutil
import subprocess
import tempfile
from collections.abc import Set
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from delivery_assurance.change_check.rules import (BrokenCopy, Decision, Verdict, Version, judge,
                                                   judge_by_tests_only)
from delivery_assurance.change_check.runs import fingerprint, run_tests
from delivery_assurance.change_check.small_bugs import SmallBug, make_small_bugs

AT_ONCE = min(6, os.cpu_count() or 1)  # each run has its own container and its own copy


@dataclass(frozen=True)
class Checked:
    version: Version
    tests_only: Decision        # method 1: run the tests and do nothing else
    full: Decision              # the full rules
    copies: tuple[BrokenCopy, ...]


def check_change(root: Path, service: str, patch: Path, tests: Path, at_risk: Set[str]) -> Checked:
    """service: the service's folder, relative to root, as the patch names it."""
    with tempfile.TemporaryDirectory() as name:
        copy = Path(name)
        before, after = copy / "before" / service, copy / "after" / service
        for folder in (before, after):
            shutil.copytree(root / service, folder, ignore=shutil.ignore_patterns("__pycache__"))
        subprocess.run(["git", "apply", str(patch.resolve())], cwd=copy / "after", check=True)
        outside = [p for p in (copy / "after").rglob("*") if not p.is_dir() and after not in p.parents]
        if outside:
            raise ValueError(f"the change touches files outside {service}, which nothing here checks")

        first = run_tests(before, tests)  # which tests there are
        if first.unfinished:
            raise RuntimeError(f"the tests don't finish without the change: {first.unfinished}")
        run = run_tests(after, tests, expected=first.all)
        version = Version(fingerprint(after), first.tests, first.image)

        tests_only = judge_by_tests_only(version, run)
        if tests_only.verdict is not Verdict.READY:
            return Checked(version, tests_only, judge(version, run, at_risk, ()), ())

        def break_copy(numbered: tuple[int, SmallBug]) -> BrokenCopy:
            number, bug = numbered
            broken = copy / f"broken-{number}" / after.name
            shutil.copytree(after, broken)
            (broken / bug.file).write_text(bug.source)
            return BrokenCopy(str(bug), bug.on_changed_line, version.code, fingerprint(broken),
                              run_tests(broken, tests, expected=run.all))

        with ThreadPoolExecutor(AT_ONCE) as pool:
            copies = tuple(pool.map(break_copy, enumerate(make_small_bugs(before, after))))
        return Checked(version, tests_only, judge(version, run, at_risk, copies), copies)
