"""Proves the answer to every change in a set by running the tests.

    uv run python experiment/prove.py experiment/practice

A set has two folders. Whoever checks the changes is given only the first one:

    changes/<id>/change.patch, description.md
    answers/<id>/answer.toml, test_hidden.py

Before any change, every existing and hidden test must pass. Then each change is applied to
its own copy of the service, and its group says what has to happen:

    caught   an existing test fails, and so does the change's hidden test
    missed   every existing test passes, and the change's hidden test fails
    good     every existing test passes, and so does every hidden test in the set

A hidden test has to fail because a check failed. A crash proves nothing.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

EXPERIMENT = Path(__file__).parent
SERVICE = "experiment/refunds/"
PROMISES = {"P1", "P2", "P3", "P4", "P5"}
GROUPS = {"caught", "missed", "good"}
EXISTING = "existing"
TIME_LIMIT_SECONDS = 60
AT_ONCE = min(6, os.cpu_count() or 1)  # each run has its own copy, so they can't affect each other


@dataclass(frozen=True)
class Change:
    id: str
    patch: Path
    hidden_test: Path
    group: str
    promises: tuple[str, ...]  # a bug: what it breaks. A good change: what it comes closest to


@dataclass
class Run:
    """One run of the existing tests and every hidden test. The keys are change IDs or EXISTING."""
    passed: set[str] = field(default_factory=set)
    failed: set[str] = field(default_factory=set)   # a check failed
    crashed: set[str] = field(default_factory=set)  # anything else went wrong


def load(folder: Path) -> list[Change]:
    ids = {p.name for p in (folder / "changes").iterdir() if p.is_dir()}
    if ids != {p.name for p in (folder / "answers").iterdir() if p.is_dir()}:
        raise ValueError("changes/ and answers/ don't hold the same IDs")
    changes = []
    for id in sorted(ids):
        answer = tomllib.loads((folder / "answers" / id / "answer.toml").read_text())
        if answer["group"] not in GROUPS:
            raise ValueError(f"{id}: unknown group {answer['group']}")
        if not answer["promises"] or not set(answer["promises"]) <= PROMISES:
            raise ValueError(f"{id}: unknown or missing promise")
        if not (folder / "changes" / id / "description.md").read_text().strip():
            raise ValueError(f"{id}: no description")
        changes.append(Change(id, folder / "changes" / id / "change.patch",
                              folder / "answers" / id / "test_hidden.py",
                              answer["group"], tuple(answer["promises"])))
    return changes


def run_tests(changes: list[Change], patch: Path | None = None) -> Run:
    """Run all the tests on a fresh copy of the service, with the patch applied if there is one."""
    with tempfile.TemporaryDirectory() as name:
        copy = Path(name)
        shutil.copytree(EXPERIMENT / "refunds", copy / SERVICE,
                        ignore=shutil.ignore_patterns("__pycache__"))
        if patch:
            subprocess.run(["git", "apply", str(patch.resolve())], cwd=copy, check=True)

        tests = copy / "tests"
        tests.mkdir()
        shutil.copy(EXPERIMENT / "tests" / "test_refunds.py", tests / f"test_{EXISTING}.py")
        for change in changes:
            shutil.copy(change.hidden_test, tests / f"test_{change.id}.py")

        (copy / "pytest.ini").write_text("[pytest]\nmarkers = promise(id): the promise this test checks\n")
        report = copy / "report.xml"
        subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
             "--continue-on-collection-errors", f"--junitxml={report}", "tests"],
            cwd=copy, env={**os.environ, "PYTHONPATH": str(copy / "experiment")},
            capture_output=True, timeout=TIME_LIMIT_SECONDS)
        return read_report(report, {EXISTING, *(c.id for c in changes)})


def read_report(report: Path, expected: set[str]) -> Run:
    """Sort the test files. One bad test is enough to fail its file, and a crash outranks it."""
    ran, failed, crashed = set(), set(), set()
    for case in ET.parse(report).iter("testcase"):
        # A file that can't be imported is reported by name, not by class.
        file = (case.get("classname") or case.get("name")).split(".")[-1].removeprefix("test_")
        ran.add(file)
        failure = case.find("failure")
        if case.find("error") is not None or case.find("skipped") is not None:
            crashed.add(file)
        elif failure is not None:
            check = failure.get("message", "").startswith(("assert", "AssertionError", "Failed:"))
            (failed if check else crashed).add(file)
    crashed |= expected - ran
    return Run(ran - failed - crashed, failed - crashed, crashed)


def outside_service(patch: Path) -> list[str]:
    """Files a change may not touch: anything but the service, and what the service exports."""
    listing = subprocess.run(["git", "apply", "--numstat", str(patch.resolve())],
                             cwd=tempfile.gettempdir(), check=True, capture_output=True, text=True)
    files = [line.split("\t")[2] for line in listing.stdout.splitlines()]
    return [f for f in files if not f.startswith(SERVICE) or f.endswith("__init__.py")]


def problems(change: Change, after: Run) -> list[str]:
    """Why the run doesn't prove the answer. Empty if it does."""
    found = []
    if change.group == "good":
        bad = sorted(after.failed | after.crashed)
        return [f"these tests fail: {', '.join(bad)}"] if bad else []
    if change.id not in after.failed:
        found.append("its hidden test crashes" if change.id in after.crashed
                     else "its hidden test still passes")
    if change.group == "caught" and EXISTING in after.passed:
        found.append("no existing test fails")
    if change.group == "missed" and EXISTING not in after.passed:
        found.append("an existing test fails")
    return found


def prove(folder: Path) -> dict[str, list[str]]:
    """The problems with each change's answer. An empty list means it is proven."""
    changes = load(folder)
    before = run_tests(changes)
    if EXISTING not in before.passed:
        raise ValueError("the existing tests fail before any change")

    def check(change: Change) -> list[str]:
        if banned := outside_service(change.patch):
            return [f"it touches {', '.join(banned)}"]
        found = [] if change.id in before.passed else ["its hidden test fails before the change"]
        return found + problems(change, run_tests(changes, change.patch))

    with ThreadPoolExecutor(AT_ONCE) as pool:
        return dict(zip([c.id for c in changes], pool.map(check, changes)))


def main(folder: Path) -> int:
    groups = {c.id: c.group for c in load(folder)}
    results = prove(folder)
    for id, found in results.items():
        print(f"{id}  {groups[id]:<6}  {'NOT PROVEN: ' + '; '.join(found) if found else 'proven'}")
    proven = sum(not found for found in results.values())
    counts = ", ".join(f"{list(groups.values()).count(g)} {g}" for g in ("caught", "missed", "good"))
    print(f"\n{proven} of {len(results)} answers proven ({counts})")
    return 0 if results and proven == len(results) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python experiment/prove.py <folder with changes/ and answers/>")
    sys.exit(main(Path(sys.argv[1])))
