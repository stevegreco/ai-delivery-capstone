"""No answer, hidden test, recorded result or list of gaps can reach a prompt."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

import compare
import prove
from delivery_assurance.change_check import check
from delivery_assurance.change_check.model import Model
from test_assistant import FakeModel

ROOT = prove.EXPERIMENT.parent
CHANGES = sorted(p.name for p in (prove.EXPERIMENT / "practice" / "changes").iterdir())
FAILS = "def test_wrong():\n    assert False\n"
ANSWERS = {"AI review": [{"reason": "", "broken_promises": [], "verdict": "READY"}],
           # Five promises, and a first test that is thrown out, so that every kind of prompt is sent.
           "assistant": [{"at_risk": [{"promise": p, "reason": "x"} for p in sorted(prove.PROMISES)]},
                         {"tests": [{"promise": "P1", "code": FAILS}]}, {"tests": []}]}


def may_be_shown(file: str, change: str) -> bool:
    """The whole list. Everything else in the repository has to stay out."""
    return (file in ("experiment/PROMISES.md", "experiment/tests/test_refunds.py",
                     f"experiment/practice/changes/{change}/change.patch",
                     f"experiment/practice/changes/{change}/description.md")
            or re.fullmatch(r"experiment/refunds/\w+\.py", file) is not None)


def prompts(method, change, experiment):
    fake = FakeModel(*ANSWERS.get(method, []))
    compare.run_method(method, experiment / "practice" / "changes" / change, experiment, lambda: Model(fake))
    return fake.asked


@pytest.fixture(scope="module")
def marked(tmp_path_factory):
    """Copies of the repository in which every line of a file that may not be shown is marked."""
    root = tmp_path_factory.mktemp("repo")
    listed = subprocess.run(["git", "ls-files", "experiment", "docs", "learn", "README.md", "AGENTS.md"],
                            cwd=ROOT, check=True, capture_output=True, text=True).stdout.splitlines()

    def copy(change):
        for file in listed:
            target = root / change / file
            target.parent.mkdir(parents=True, exist_ok=True)
            if may_be_shown(file, change):
                shutil.copy(ROOT / file, target)
            elif (ROOT / file).exists():
                target.write_text("".join(f"SECRET {file}: {line}\n"
                                          for line in (ROOT / file).read_text().splitlines()) or "SECRET")
        return root / change / "experiment"
    return copy


@pytest.mark.parametrize("change", CHANGES)
def test_nothing_that_is_off_the_list_reaches_a_prompt(marked, change, monkeypatch):
    # The second try hears only about small bugs on changed lines, so running the others adds nothing.
    make = check.make_small_bugs
    monkeypatch.setattr(check, "make_small_bugs", lambda *a: [b for b in make(*a) if b.on_changed_line])
    experiment = marked(change)
    hidden = [f for f in (experiment / "practice").rglob("*") if f.is_file() and "SECRET" in f.read_text()]
    assert {"answer.toml", "test_hidden.py", "r-03.txt"} <= {f.name for f in hidden}
    assert "SECRET" in (experiment / "GAPS.md").read_text()

    asked = prompts("AI review", change, experiment) + prompts("assistant", change, experiment)
    assert len(asked) == (3 if change == "p04" else 4)  # p04 fails an existing test, so there is no retry
    for prompt in asked:
        assert "SECRET" not in prompt
        assert change not in prompt  # nor the ID, which a recorded result could be matched to


def test_the_instructions_hold_nothing_from_the_answers():
    """The prompts are written by hand, so look for whole lines of what they may not repeat."""
    secret = [prove.EXPERIMENT / "GAPS.md", *(prove.EXPERIMENT / "practice" / "answers").rglob("*.*"),
              *(prove.EXPERIMENT / "practice" / "results").iterdir()]
    prompts_file = (ROOT / "src/delivery_assurance/change_check/prompts.py").read_text()
    lines = {line.strip() for file in secret if file.suffix in (".md", ".toml", ".py", ".txt")
             for line in file.read_text().splitlines() if len(line.strip()) > 25}
    assert lines
    assert not [line for line in lines if line in prompts_file]


def test_the_model_is_asked_only_through_the_model_class():
    """Any other way to ask could skip the checks above."""
    folder = ROOT / "src" / "delivery_assurance" / "change_check"
    users = {p.name for p in folder.glob("*.py") if "delivery_assurance.llm" in p.read_text()}
    readers = {p.name for p in folder.glob("*.py") if "delivery_assurance.change_check.brief" in p.read_text()}
    assert users == {"model.py"} and readers == {"assistant.py", "review.py"}
