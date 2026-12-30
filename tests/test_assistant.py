"""The assistant and the AI review with a made-up model: no network, no key, no cost."""

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from delivery_assurance.change_check.assistant import assist
from delivery_assurance.change_check.brief import read_brief
from delivery_assurance.change_check.check import before_and_after
from delivery_assurance.change_check.model import Model
from delivery_assurance.change_check.review import review
from delivery_assurance.change_check.rules import Verdict
from delivery_assurance.llm import LLMRefusal

SERVICE = '__all__ = ["is_in_time"]\n\ndef is_in_time(days):\n    return days <= 14\n'
FAR = "from shop import is_in_time\n\ndef test_far():\n    assert is_in_time(5) and not is_in_time(40)\n"
AT_THE_LIMIT = FAR.replace("5)", "14)").replace("40", "15")
WRONG = FAR.replace("5)", "50)")
RISK = {"at_risk": [{"promise": "P1", "reason": "the limit changed"}]}


def written(*codes, promise="P1"):
    return {"tests": [{"promise": promise, "code": code} for code in codes]}


class FakeModel:
    """Gives the answers in order and remembers what it was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, version, instructions, text, **options):
        self.asked.append(instructions + text)
        answer = self.answers.pop(0)
        result = SimpleNamespace(text=json.dumps(answer), stop_reason="end_turn", cost_usd=Decimal("0.01"),
                                 input_tokens=1, output_tokens=1, cache_read_tokens=0, cache_write_tokens=0)
        if answer == "refuse":
            result.call_id = 1
            raise LLMRefusal(result, None)
        if answer == "cut off":
            result.stop_reason = "max_tokens"
        return result


@pytest.fixture
def change(tmp_path):
    """Runs a method on `return days <= 14` changed to another line."""
    def run(method, line, *answers):
        for path, text in (("shop/__init__.py", SERVICE), ("PROMISES.md", "P1: until day 14"),
                           ("tests/test_shop.py", FAR), ("change/description.md", "Tidy the limit"),
                           ("change/change.patch",
                            "--- a/shop/__init__.py\n+++ b/shop/__init__.py\n@@ -3,2 +3,2 @@\n"
                            f" def is_in_time(days):\n-    return days <= 14\n+    {line}\n")):
            (tmp_path / path).parent.mkdir(exist_ok=True)
            (tmp_path / path).write_text(text)
        fake = FakeModel(*answers)
        model = Model(fake)
        with before_and_after(tmp_path, "shop", tmp_path / "change/change.patch") as (before, after):
            brief = read_brief(before, tmp_path / "tests", tmp_path / "PROMISES.md", tmp_path / "change", {"P1"})
            result = (review(brief, model) if method is review
                      else assist(brief, before, after, tmp_path / "tests", model))
        assert not fake.answers, "the model was asked less often than expected"
        assert model.cost_usd == Decimal("0.01") * len(fake.asked)
        return result, fake.asked
    return run


def test_a_good_change_with_good_tests_is_ready(change):
    result, asked = change(assist, "return not days > 14", RISK, written(AT_THE_LIMIT))
    assert result.decision.verdict is Verdict.READY
    assert result.at_risk == {"P1": "the limit changed"} and len(result.tests) == 1
    assert len(asked) == 2 and "P1: the limit changed" in asked[1]


def test_a_bug_the_existing_tests_miss_is_caught(change):
    result, asked = change(assist, "return days <= 15", RISK, written(AT_THE_LIMIT))
    assert result.decision.verdict is Verdict.NOT_READY
    assert not result.retried and len(asked) == 2  # the model never hears that its test failed


def test_a_test_that_agrees_with_the_bug_is_thrown_out(change):
    agrees = AT_THE_LIMIT.replace("14)", "15)").replace("not is_in_time(15)", "not is_in_time(16)")
    result, _ = change(assist, "return days <= 15", RISK, written(agrees), written())
    assert result.decision.verdict is Verdict.CANT_TELL
    assert [o.why for o in result.thrown_out] == ["it fails on the code before the change"]


def test_the_retry_says_what_fell_short_and_can_catch_the_bug(change):
    result, asked = change(assist, "return days <= 15", RISK, written(FAR, WRONG), written(AT_THE_LIMIT))
    assert result.retried and result.decision.verdict is Verdict.NOT_READY
    assert len(result.tests) == 2 and len(result.thrown_out) == 1
    assert "it fails on the code before the change" in asked[2]
    assert "no test noticed a small bug on a changed line: __init__.py:4 15 -> 16" in asked[2]


def test_there_is_only_one_retry(change):
    result, asked = change(assist, "return days <= 15", RISK, written(FAR), written(FAR))
    assert result.decision.verdict is Verdict.CANT_TELL and len(asked) == 3


def test_with_no_promise_at_risk_no_tests_are_written(change):
    result, asked = change(assist, "return not days > 14", {"at_risk": []})
    assert result.decision.verdict is Verdict.CANT_TELL and len(asked) == 1  # changed lines lack proof


@pytest.mark.parametrize("answers", [
    ["refuse"], ["cut off"], [{"wrong": 1}], [{"at_risk": [{"promise": "P9", "reason": ""}]}],
    [RISK, "refuse"], [RISK, {"tests": ["x"]}], [RISK, written(FAR), "refuse"]])
def test_a_step_without_an_answer_means_cant_tell(change, answers):
    result, _ = change(assist, "return not days > 14", *answers)
    assert result.decision.verdict is Verdict.CANT_TELL
    assert result.decision.reasons[0].startswith("a step didn't finish")


def test_the_review_gives_its_own_verdict(change):
    result, asked = change(review, "return days <= 15",
                           {"reason": "Day 15 passes.", "broken_promises": ["P1"], "verdict": "NOT READY"})
    assert result.decision.verdict is Verdict.NOT_READY and result.broken_promises == ("P1",)
    assert len(asked) == 1
    assert change(review, "return days <= 15", "refuse")[0].decision.verdict is Verdict.CANT_TELL


def test_both_methods_see_the_same_material(change):
    _, reviewed = change(review, "return days <= 15",
                         {"reason": "", "broken_promises": [], "verdict": "READY"})
    _, assisted = change(assist, "return days <= 15", RISK, written(AT_THE_LIMIT))
    material = reviewed[0][reviewed[0].index("<promises>"):]
    assert all(material in prompt for prompt in assisted)
    for shown in ("P1: until day 14", "return days <= 14", "test_far", "Tidy the limit", "+    return days <= 15"):
        assert shown in material
