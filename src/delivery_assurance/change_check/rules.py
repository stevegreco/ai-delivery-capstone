"""The rules that decide a verdict. No AI and no test runs: evidence goes in, a verdict comes out.

A run counts only if it ran exactly the code, the tests and the image being judged. A run that
doesn't count is missing proof, so it can lead to CAN'T TELL but never to READY.
"""

from collections.abc import Sequence, Set
from dataclasses import dataclass
from enum import StrEnum

from delivery_assurance.change_check.runs import Run


class Verdict(StrEnum):
    READY = "READY"
    NOT_READY = "NOT READY"
    CANT_TELL = "CAN'T TELL"


@dataclass(frozen=True)
class Version:
    """Exactly what is being judged."""
    code: str
    tests: str
    image: str


@dataclass(frozen=True)
class BrokenCopy:
    """The changed service with one small bug in it, and what the tests said about it."""
    bug: str        # for people
    on_changed_line: bool
    made_from: str  # the fingerprint of the code the bug was put into
    code: str       # the fingerprint of the copy
    run: Run


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reasons: tuple[str, ...]


def judge_by_tests_only(version: Version, run: Run) -> Decision:
    """Method 1 of the experiment: run the tests and do nothing else."""
    if (run.code, run.tests, run.image) != (version.code, version.tests, version.image):
        return Decision(Verdict.CANT_TELL, ("the tests ran on something else",))
    if run.unfinished:
        return Decision(Verdict.CANT_TELL, (f"the test run didn't finish: {run.unfinished}",))
    if run.failed:
        return Decision(Verdict.NOT_READY, tuple(f"{t} fails" for t in sorted(run.failed)))
    if not run.passed:
        return Decision(Verdict.CANT_TELL, ("no test ran",))
    return Decision(Verdict.READY, ("every test passes",))


def judge(version: Version, run: Run, at_risk: Set[str], copies: Sequence[BrokenCopy]) -> Decision:
    """The first rule that matches wins.

    NOT READY   a test fails
    CAN'T TELL  the run didn't finish, or a promise at risk has no test that noticed a small bug,
                or no test noticed a small bug on a line that changed
    READY       everything else
    """
    tests_only = judge_by_tests_only(version, run)
    if tests_only.verdict is not Verdict.READY:
        return tests_only

    noticed = [noticed_by(copy, version, run) for copy in copies]
    protected = {promise for tests in noticed for test in tests
                 for promise in run.promises.get(test, ())}
    missing = [f"no test for {promise} noticed a small bug" for promise in sorted(at_risk - protected)]
    missing += [f"no test noticed a small bug on a changed line: {copy.bug}"
                for copy, tests in zip(copies, noticed) if copy.on_changed_line and not tests]
    if missing:
        return Decision(Verdict.CANT_TELL, tuple(missing))
    return Decision(Verdict.READY, ("every test passes, and the tests noticed the small bugs that matter",))


def noticed_by(copy: BrokenCopy, version: Version, run: Run) -> Set[str]:
    """The tests that pass on the change and fail on the broken copy. A timeout notices nothing."""
    counts = (copy.made_from == version.code != copy.code
              and (copy.run.code, copy.run.tests, copy.run.image)
              == (copy.code, version.tests, version.image))
    return copy.run.failed & run.passed if counts else frozenset()
