"""The assistant: AI names the promises at risk and writes tests for them, and fixed rules decide.

    1. The model names the promises at risk.
    2. It writes tests for them. Tests that may not count are thrown out (ai_tests.py).
    3. The rules from R-03 judge the change, with the existing tests and the AI's.
    4. If something fell short, the model hears what and adds tests once. Then the rules judge again.

The model never hears that a test failed on the changed code. It could rewrite the test until it passes,
and that would hide the bug. Such a failure is NOT READY at once.
"""

import tempfile
from collections.abc import Mapping, Set
from dataclasses import dataclass
from pathlib import Path

from delivery_assurance.change_check.ai_tests import AITest, ThrownOut, add_to, sort_out
from delivery_assurance.change_check.brief import Brief
from delivery_assurance.change_check.check import AT_ONCE, Checked, check_versions
from delivery_assurance.change_check.model import Model, NoAnswer
from delivery_assurance.change_check.prompts import (NAME_PROMISES, WRITE_TESTS, promises_schema,
                                                     tests_schema)
from delivery_assurance.change_check.rules import Decision, Verdict


@dataclass(frozen=True)
class Assisted:
    decision: Decision
    at_risk: Mapping[str, str]  # promise -> why
    tests: tuple[AITest, ...] = ()
    thrown_out: tuple[ThrownOut, ...] = ()
    retried: bool = False


def assist(brief: Brief, before: Path, after: Path, tests: Path, model: Model) -> Assisted:
    """before and after: the service without and with the change. tests: the existing tests."""
    at_risk: dict[str, str] = {}
    kept: list[AITest] = []
    out: list[ThrownOut] = []
    retried = False

    def result(decision: Decision) -> Assisted:
        return Assisted(decision, at_risk, tuple(kept), tuple(out), retried)

    try:
        at_risk |= name_promises(brief, model)
        if at_risk:
            kept, out = sort_out(write_tests(brief, at_risk, model), before, at_risk.keys(), AT_ONCE)
        checked = check_with(kept, before, after, tests, at_risk.keys())
        if at_risk and (feedback := what_fell_short(checked, kept, out)):
            retried = True
            more, more_out = sort_out(write_tests(brief, at_risk, model, feedback), before,
                                      at_risk.keys(), AT_ONCE)
            out += more_out
            if more:
                kept += more
                checked = check_with(kept, before, after, tests, at_risk.keys())
        return result(checked.full)
    except NoAnswer as error:
        return result(Decision(Verdict.CANT_TELL, (f"a step didn't finish: {error}",)))


def name_promises(brief: Brief, model: Model) -> dict[str, str]:
    answer = model.ask(NAME_PROMISES, brief.text, promises_schema(brief.promise_ids))
    try:
        named = {item["promise"]: item["reason"] for item in answer["at_risk"]}
    except (KeyError, TypeError) as error:
        raise NoAnswer("the list of promises has the wrong shape") from error
    if unknown := named.keys() - brief.promise_ids:
        raise NoAnswer(f"it named promises that don't exist: {', '.join(sorted(unknown))}")
    return named


def write_tests(brief: Brief, at_risk: Mapping[str, str], model: Model, feedback: str = "") -> list[AITest]:
    risks = "\n".join(f"{promise}: {why}" for promise, why in sorted(at_risk.items()))
    text = f"{brief.text}\n\n<promises_at_risk>\n{risks}\n</promises_at_risk>"
    answer = model.ask(WRITE_TESTS, f"{text}\n\n{feedback}" if feedback else text, tests_schema(at_risk))
    try:
        return [AITest(item["promise"], item["code"]) for item in answer["tests"]]
    except (KeyError, TypeError) as error:
        raise NoAnswer("the list of tests has the wrong shape") from error


def check_with(ai_tests: list[AITest], before: Path, after: Path, existing: Path,
               at_risk: Set[str]) -> Checked:
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name, "tests")
        add_to(existing, ai_tests, folder)
        return check_versions(before, after, folder, at_risk)


def what_fell_short(checked: Checked, kept: list[AITest], out: list[ThrownOut]) -> str:
    """What the model hears before its second try. Empty if there is no second try.

    Only a change whose tests all pass gets this far, so nothing here can say that one failed on it.
    """
    if checked.tests_only.verdict is not Verdict.READY:
        return ""
    gaps = checked.full.reasons if checked.full.verdict is Verdict.CANT_TELL else ()
    if not gaps and not out:
        return ""
    parts = ["This is your second and last try. Write only additional tests, and don't repeat a test that "
             "was kept."]
    parts += [f"<kept_test>\n{test.code.strip()}\n</kept_test>" for test in kept]
    parts += [f"<thrown_out_test reason=\"{item.why}\">\n{item.test.code.strip()}\n</thrown_out_test>"
              for item in out]
    if gaps:
        parts.append("Small bugs were put into copies of the changed code, one at a time, to see whether a "
                     "test notices. This is still missing:\n" + "\n".join(f"- {gap}" for gap in gaps))
    return "\n\n".join(parts)
