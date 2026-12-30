"""The small bugs: which edits are made, and which of them are on a changed line."""

import ast
from pathlib import Path

import pytest

from delivery_assurance.change_check.small_bugs import changed_lines, edits, make_small_bugs

SERVICE = Path(__file__).parent.parent / "experiment" / "refunds"


@pytest.mark.parametrize("code, expected", [
    ("a <= b", [("edge", "a < b"), ("opposite", "a > b")]),
    ("a == b", [("opposite", "a != b")]),
    ("a not in b", [("opposite", "a in b")]),
    ("a < b < c", [("edge", "a <= b < c"), ("opposite", "a >= b < c"),
                   ("edge", "a < b <= c"), ("opposite", "a < b >= c")]),
    ("14", [("limit", "15"), ("limit", "13")]),
    ("(True, 1.5, 'a')", []),
])
def test_each_edit(code, expected):
    made = [(kind, now) for kind, _, _, _, now, _ in edits(code)]
    assert made == expected


def test_a_removed_check_leaves_the_rest():
    text = "if late:\n    refuse()\npay()"
    [(kind, *_, source)] = edits(text)
    assert kind == "check"
    assert source == "if False:\n    refuse()\npay()"


def test_each_bug_is_one_edit_to_the_original():
    text = (SERVICE / "service.py").read_text()
    original = ast.unparse(ast.parse(text)).splitlines()
    for *_, source in edits(text):
        broken = source.splitlines()
        assert len(broken) == len(original)
        assert sum(a != b for a, b in zip(original, broken)) == 1


def test_only_new_and_rewritten_lines_have_changed():
    assert changed_lines("a\nb\nc\n", "a\nB\nc\nd\n") == {2, 4}
    assert changed_lines("a\nb\n", "a\n") == set()
    assert changed_lines("", "a\nb\n") == {1, 2}


def test_bugs_on_changed_lines_are_marked(tmp_path):
    before, after = tmp_path / "before", tmp_path / "after"
    for folder, limit in ((before, 14), (after, 15)):
        folder.mkdir()
        (folder / "rules.py").write_text(f"DAYS = {limit}\ndef ok(d): return d <= DAYS\n")
    (after / "new.py").write_text("LIMIT = 5\n")
    marked = {str(b): b.on_changed_line for b in make_small_bugs(before, after)}
    assert marked == {"new.py:1 5 -> 6": True, "new.py:1 5 -> 4": True,
                      "rules.py:1 15 -> 16": True, "rules.py:1 15 -> 14": True,
                      "rules.py:2 d <= DAYS -> d < DAYS": False,
                      "rules.py:2 d <= DAYS -> d > DAYS": False}


def test_the_service_has_38():
    bugs = make_small_bugs(SERVICE, SERVICE)
    assert len(bugs) == 38
    assert not any(b.on_changed_line for b in bugs)
