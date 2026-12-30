"""One change checked from start to finish in real containers, and the scoring around it."""

import shutil

import pytest

import prove
import score
from delivery_assurance.change_check.check import check_change
from delivery_assurance.change_check.rules import Verdict

SERVICE = "def is_in_time(days):\n    return days <= 14\n"
AT_THE_LIMIT = """
import pytest
from shop import is_in_time

@pytest.mark.promise("P1")
def test_limit(): assert is_in_time(14) and not is_in_time(15)
"""
FAR_FROM_IT = AT_THE_LIMIT.replace("14", "5").replace("15", "40")


@pytest.fixture
def check(tmp_path):
    def run(line, test, file="shop/__init__.py"):
        for path, text in (("shop/__init__.py", SERVICE), ("checks/test_shop.py", test)):
            (tmp_path / path).parent.mkdir(exist_ok=True)
            (tmp_path / path).write_text(text)
        patch = tmp_path / "change.patch"
        if file == "shop/__init__.py":
            patch.write_text(f"--- a/{file}\n+++ b/{file}\n@@ -1,2 +1,2 @@\n def is_in_time(days):\n"
                             f"-    return days <= 14\n+    {line}\n")
        else:
            patch.write_text(f"--- /dev/null\n+++ b/{file}\n@@ -0,0 +1 @@\n+{line}\n")
        return check_change(tmp_path, "shop", patch, tmp_path / "checks", {"P1"})
    return run


def test_a_good_change_with_tests_that_notice_is_ready(check):
    result = check("return not days > 14", AT_THE_LIMIT)
    assert result.full.verdict is result.tests_only.verdict is Verdict.READY
    assert len(result.copies) == 4
    assert all(c.on_changed_line and c.run.failed for c in result.copies)


def test_tests_that_would_miss_a_bug_on_the_changed_line_cant_tell(check):
    result = check("return days <= 15", FAR_FROM_IT)
    assert result.tests_only.verdict is Verdict.READY
    assert result.full.verdict is Verdict.CANT_TELL
    assert "no test noticed a small bug on a changed line: __init__.py:2 15 -> 16" in result.full.reasons


@pytest.mark.parametrize("line", ["return days <= 15", "return days <="])  # wrong, and not even Python
def test_a_change_that_breaks_a_test_is_not_ready(check, line):
    result = check(line, AT_THE_LIMIT)
    assert result.full.verdict is result.tests_only.verdict is Verdict.NOT_READY
    assert not result.copies


def test_a_change_outside_the_service_is_refused(check):
    with pytest.raises(ValueError, match="outside shop"):
        check("x = 1", AT_THE_LIMIT, file="other.py")


def test_the_check_runs_without_the_answers(tmp_path):
    shutil.copytree(prove.EXPERIMENT / "practice" / "changes" / "p04", tmp_path / "p04")
    checked = score.check_all(tmp_path)
    assert checked["p04"].full.verdict is Verdict.NOT_READY


def test_the_counts():
    verdicts = {"a": Verdict.NOT_READY, "b": Verdict.READY, "c": Verdict.CANT_TELL,
                "d": Verdict.READY, "e": Verdict.NOT_READY}
    groups = {"a": "caught", "b": "missed", "c": "missed", "d": "good", "e": "good"}
    assert [line.split("  ")[-1].strip() for line in score.count(verdicts, groups)] == [
        "1 of 3", "1 of 3", "1 of 2", "1 of 2", "1 bugs, 0 good changes"]
