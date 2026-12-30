"""The verdict rules, on made-up evidence."""

from dataclasses import replace

import pytest

from delivery_assurance.change_check.rules import (BrokenCopy, Verdict, Version, judge,
                                                   judge_by_tests_only)
from delivery_assurance.change_check.runs import Run

VERSION = Version("new", "tests", "image")
PASSES = Run("new", "tests", "image", passed={"a", "b"}, promises={"a": {"P1"}, "b": {"P2"}})
FAILS = replace(PASSES, passed={"b"}, failed={"a"})
TIMEOUT = Run("new", "tests", "image", unfinished="it took longer than 30 seconds")


def copy(failed=(), changed=False, **run):
    result = Run("broken", "tests", "image", passed={"a", "b"} - set(failed), failed=set(failed))
    return BrokenCopy("14 -> 15", changed, "new", "broken", replace(result, **run))


NOTICED = [copy({"a"}), copy({"b"}, changed=True)]


def verdict(run=PASSES, at_risk=frozenset({"P1"}), copies=NOTICED):
    return judge(VERSION, run, at_risk, copies).verdict


def test_ready():
    assert verdict() is Verdict.READY


def test_a_failing_test_means_not_ready():
    decision = judge(VERSION, FAILS, {"P1"}, NOTICED)
    assert decision.verdict is Verdict.NOT_READY
    assert decision.reasons == ("a fails",)


def test_a_timeout_means_cant_tell():
    decision = judge(VERSION, TIMEOUT, {"P1"}, NOTICED)
    assert decision.verdict is Verdict.CANT_TELL
    assert decision.reasons == ("the test run didn't finish: it took longer than 30 seconds",)


def test_a_promise_at_risk_needs_a_test_that_noticed_something():
    decision = judge(VERSION, PASSES, {"P1", "P5"}, NOTICED)
    assert decision.verdict is Verdict.CANT_TELL
    assert decision.reasons == ("no test for P5 noticed a small bug",)
    assert verdict(copies=[]) is Verdict.CANT_TELL


def test_an_unnoticed_bug_matters_only_on_a_changed_line():
    assert verdict(copies=[*NOTICED, copy()]) is Verdict.READY
    assert verdict(copies=[*NOTICED, copy(changed=True)]) is Verdict.CANT_TELL


def test_a_timeout_on_a_broken_copy_notices_nothing():
    late = copy(changed=True, passed=frozenset(), unfinished="it took longer than 30 seconds")
    assert verdict(copies=[*NOTICED, late]) is Verdict.CANT_TELL
    assert verdict(copies=[*NOTICED, replace(late, on_changed_line=False)]) is Verdict.READY


@pytest.mark.parametrize("part", ["code", "tests", "image"])
@pytest.mark.parametrize("run", [PASSES, FAILS])
def test_a_run_of_something_else_proves_nothing(part, run):
    assert verdict(run=replace(run, **{part: "other"})) is Verdict.CANT_TELL


@pytest.mark.parametrize("stale", [
    replace(NOTICED[0], made_from="old"),
    replace(NOTICED[0], code="new", run=replace(NOTICED[0].run, code="new")),  # not broken at all
    *(replace(NOTICED[0], run=replace(NOTICED[0].run, **{p: "other"})) for p in ("code", "tests", "image")),
])
def test_a_broken_copy_of_something_else_proves_nothing(stale):
    assert verdict(copies=[stale, NOTICED[1]]) is Verdict.CANT_TELL


@pytest.mark.parametrize("run, expected", [
    (PASSES, Verdict.READY), (FAILS, Verdict.NOT_READY), (TIMEOUT, Verdict.CANT_TELL),
    (replace(PASSES, passed=frozenset()), Verdict.CANT_TELL),
])
def test_tests_only(run, expected):
    assert judge_by_tests_only(VERSION, run).verdict is expected
