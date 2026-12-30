"""Test runs in the container: what they report, what they can't do, and what they are tied to."""

import re
import tomllib
from pathlib import Path

import pytest

from delivery_assurance.change_check import runs
from delivery_assurance.change_check.runs import fingerprint, read_report, run_tests

RAN = ("code", "tests", "image")


@pytest.fixture
def folders(tmp_path):
    """Writes a one-file service and a test file, and returns their folders."""
    def write(test, service="LIMIT = 14\n"):
        for name, file, text in (("shop", "__init__.py", service), ("checks", "test_shop.py", test)):
            (tmp_path / name).mkdir(exist_ok=True)
            (tmp_path / name / file).write_text(text)
        return tmp_path / "shop", tmp_path / "checks"
    return write


def test_a_run_reports_each_test_with_its_promise(folders):
    run = run_tests(*folders("""
import pytest, shop

@pytest.mark.promise("P1")
def test_right(): assert shop.LIMIT == 14
def test_wrong(): assert shop.LIMIT == 15
def test_crash(): shop.nothing
"""))
    assert not run.unfinished
    assert run.passed == {"tests.test_shop::test_right"}
    assert run.failed == {"tests.test_shop::test_wrong", "tests.test_shop::test_crash"}
    assert run.promises["tests.test_shop::test_right"] == {"P1"}


def test_the_container_keeps_tests_away_from_the_machine(folders, monkeypatch):
    monkeypatch.setenv("A_SECRET", "x")
    run = run_tests(*folders("""
import os, pathlib, socket, pytest

def test_no_network():
    with pytest.raises(OSError): socket.create_connection(("1.1.1.1", 53), timeout=2)
def test_no_secrets(): assert "A_SECRET" not in os.environ
def test_not_admin(): assert os.getuid() != 0
def test_only_the_copies(): assert sorted(os.listdir("/work")) == ["shop", "tests"]
@pytest.mark.parametrize("place", ["/work/shop/__init__.py", "/work/new", "/runner/new", "/new"])
def test_no_writing(place):
    with pytest.raises(OSError): pathlib.Path(place).write_text("x")
"""))
    assert not run.unfinished
    assert len(run.passed) == 8 and not run.failed


@pytest.mark.parametrize("body, why", [
    ("while True: pass", "it took longer than 3 seconds"),
    ("bytearray(10**9)", "it was killed"),
    ("import os; os._exit(0)", "it left no readable report"),
    ("import pytest; pytest.skip()", "was skipped"),
])
def test_a_run_without_an_answer_did_not_finish(folders, body, why):
    run = run_tests(*folders(f"def test_a(): assert True\ndef test_b():\n    {body}\n"), seconds=3)
    assert why in run.unfinished
    assert not run.all


def test_tests_that_no_longer_load_have_failed(folders):
    test = "from shop import LIMIT\ndef test_a(): assert LIMIT\n"
    before = run_tests(*folders(test))
    after = run_tests(*folders(test, service="OTHER = 1\n"), expected=before.all)
    assert after.failed == before.passed == {"tests.test_shop::test_a"}


def report(tmp_path, *names):
    file = tmp_path / "report.xml"
    file.write_text(f"<s>{''.join(f'<testcase classname="t" name="{n}"/>' for n in names)}</s>")
    return file


def test_a_missing_test_means_no_answer(tmp_path):
    run = read_report(report(tmp_path, "a"), 0, RAN, expected={"t::a", "t::b"})
    assert run.unfinished == "1 tests are missing from the report"


def test_an_exit_code_that_contradicts_the_report_means_no_answer(tmp_path):
    assert "contradicts" in read_report(report(tmp_path, "a"), 1, RAN).unfinished
    assert not read_report(report(tmp_path, "a"), 0, RAN).unfinished


def test_a_fingerprint_changes_with_any_name_or_content(tmp_path):
    (tmp_path / "a.py").write_text("x = 1")
    first = fingerprint(tmp_path)
    assert fingerprint(tmp_path) == first
    (tmp_path / "a.py").write_text("x = 1  # a comment")
    second = fingerprint(tmp_path)
    (tmp_path / "a.py").rename(tmp_path / "b.py")
    assert len({first, second, fingerprint(tmp_path)}) == 3


def test_a_link_is_refused(tmp_path):
    (tmp_path / "a.py").symlink_to("/etc/hosts")
    with pytest.raises(ValueError, match="is a link"):
        fingerprint(tmp_path)


def test_the_image_has_the_versions_in_the_lock_file():
    lock = tomllib.loads((Path(__file__).parent.parent / "uv.lock").read_text())
    locked = {p["name"]: p.get("version") for p in lock["package"]}
    pins = dict(re.findall(r"(\w+)==(\S+)", (runs.CONTAINER / "Dockerfile").read_text()))
    assert "pytest" in pins
    assert pins == {name: locked[name] for name in pins}
