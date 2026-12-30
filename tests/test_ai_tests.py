"""Which AI-written tests may count."""

import pytest

from delivery_assurance.change_check.ai_tests import AITest, add_to, exported, problem_in, sort_out

GOOD = "from shop import is_in_time\n\ndef test_limit():\n    assert is_in_time(14) and not is_in_time(15)\n"


def problem(code, promise="P1"):
    return problem_in(AITest(promise, code), {"P1"}, "shop", {"is_in_time"})


@pytest.fixture
def shop(tmp_path):
    folder = tmp_path / "shop"
    folder.mkdir()
    (folder / "__init__.py").write_text(
        '__all__ = ["is_in_time"]\n\ndef is_in_time(days):\n    return days <= 14\n')
    return folder


def test_a_good_test_may_run():
    assert problem(GOOD) == ""
    assert problem(GOOD.replace("from shop import is_in_time", "import shop\nfrom datetime import date")
                   .replace("is_in_time(", "shop.is_in_time(")) == ""


@pytest.mark.parametrize("code, why", [
    ("def test_a(:", "it isn't valid Python"),
    ("x = 1", "it has 0 test functions instead of one"),
    (GOOD + "\ndef test_b(): pass", "it has 2 test functions instead of one"),
    ("import os\n" + GOOD, "it imports os"),
    ("from shop.limits import DAYS\n" + GOOD, "it imports from shop.limits"),
    ("from . import x\n" + GOOD, "it imports from a relative path"),
    ("from shop import DAYS\n" + GOOD, "it uses DAYS, which shop doesn't export"),
    ("import shop\n" + GOOD + "    assert shop.DAYS", "it uses DAYS, which shop doesn't export"),
    (GOOD + "    assert is_in_time._days", "it uses _days, which is internal"),
    ("import pytest\n@pytest.mark.promise('P2')\n" + GOOD.split("\n\n")[1], "it labels itself with a promise"),
])
def test_a_test_that_breaks_a_rule_is_thrown_out(code, why):
    assert problem(code) == why


def test_a_test_for_another_promise_is_thrown_out():
    assert problem(GOOD, "P2") == "P2 is not one of the promises at risk"


def test_exports_are_read_without_running_the_code(shop):
    assert exported(shop) == {"is_in_time"}


def test_only_tests_that_pass_before_the_change_are_kept(shop):
    good = AITest("P1", GOOD)
    wrong = AITest("P1", GOOD.replace("15", "14"))
    skips = AITest("P1", GOOD + "    import pytest\n    pytest.skip()\n")
    kept, out = sort_out([wrong, good, skips], shop, {"P1"}, at_once=3)
    assert kept == [good]
    assert [(o.test, o.why.split(":")[0]) for o in out] == [
        (wrong, "it fails on the code before the change"),
        (skips, "it doesn't finish on the code before the change")]


def test_the_ai_cannot_replace_an_existing_test(tmp_path):
    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "test_ai_1.py").write_text("")
    with pytest.raises(ValueError, match="already a test file"):
        add_to(existing, [AITest("P1", GOOD)], tmp_path / "all")
