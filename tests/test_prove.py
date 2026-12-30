"""The proof script accepts the practice answers and rejects wrong ones."""

import shutil

import pytest

import prove

PRACTICE = prove.EXPERIMENT / "practice"


@pytest.fixture
def one_change(tmp_path):
    """Copies one practice change into a set of its own, so a test can spoil it."""
    def copy(id):
        for part in ("changes", "answers"):
            shutil.copytree(PRACTICE / part / id, tmp_path / part / id)
        return tmp_path
    return copy


def edit(file, old, new):
    text = file.read_text()
    assert old in text
    file.write_text(text.replace(old, new))


def test_every_practice_answer_is_proven():
    results = prove.prove(PRACTICE)
    assert len(results) == 6
    assert not any(results.values())


@pytest.mark.parametrize("id, group, wrong, problem", [
    ("p01", "good", "missed", "its hidden test still passes"),
    ("p02", "missed", "good", "these tests fail: p02"),
    ("p02", "missed", "caught", "no existing test fails"),
    ("p04", "caught", "missed", "an existing test fails"),
])
def test_a_wrong_group_is_reported(one_change, id, group, wrong, problem):
    folder = one_change(id)
    edit(folder / "answers" / id / "answer.toml", f'"{group}"', f'"{wrong}"')
    assert prove.prove(folder) == {id: [problem]}


def test_a_hidden_test_that_fails_before_the_change_proves_nothing(one_change):
    folder = one_change("p02")
    edit(folder / "answers" / "p02" / "test_hidden.py", "== 800_00", "== 1")
    assert prove.prove(folder) == {"p02": ["its hidden test fails before the change"]}


def test_a_crash_is_not_a_failed_check(one_change):
    folder = one_change("p02")
    edit(folder / "changes" / "p02" / "change.patch", "sum(amounts)", "sum(amount)")
    assert "its hidden test crashes" in prove.prove(folder)["p02"]


def test_a_change_may_not_touch_the_tests(one_change):
    folder = one_change("p02")
    edit(folder / "changes" / "p02" / "change.patch",
         "experiment/refunds/totals.py", "experiment/tests/test_refunds.py")
    assert prove.prove(folder) == {"p02": ["it touches experiment/tests/test_refunds.py"]}
