"""Runs tests in a container and says what happened, tied to exactly what ran.

Every run gets a new container with no network, no secrets and fixed limits. It sees a copy of
the service and the tests, and nothing else of this machine.

A test that crashes has failed. A run that didn't finish says nothing about any test.
"""

import hashlib
import os
import shutil
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Set
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

CONTAINER = Path(__file__).parent / "container"
TIME_LIMIT_SECONDS = 30
LIMITS = ["--network=none", "--read-only", "--tmpfs=/tmp:size=64m", "--memory=256m",
          "--memory-swap=256m", "--pids-limit=64", "--cpus=1", "--ulimit=fsize=10000000",
          "--cap-drop=ALL", "--security-opt=no-new-privileges"]
OUT_OF_MEMORY = 137  # the exit code of a killed process


@dataclass(frozen=True)
class Run:
    # What ran. A result is proof for this code, these tests and this image, and no others.
    code: str
    tests: str
    image: str
    # What happened.
    passed: Set[str] = frozenset()
    failed: Set[str] = frozenset()
    promises: Mapping[str, Set[str]] = field(default_factory=dict)  # test -> the promises it checks
    unfinished: str = ""  # why there is no result. Empty if the run finished

    @property
    def all(self) -> Set[str]:
        return self.passed | self.failed


def fingerprint(folder: Path) -> str:
    """The same for two folders only if every file's path and content are the same."""
    whole = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"{path.name} is a link, so it could point outside the folder")
        if path.is_file():
            content = hashlib.sha256(path.read_bytes()).hexdigest()
            whole.update(f"{path.relative_to(folder).as_posix()}\0{content}\n".encode())
    return whole.hexdigest()


@cache
def build_image() -> str:
    """The ID of the image the tests run in. Docker reuses it if nothing changed."""
    built = subprocess.run(["docker", "build", "--quiet", str(CONTAINER)],
                           capture_output=True, text=True)
    if built.returncode:
        raise RuntimeError(f"Docker can't build the test image: {built.stderr.strip()}")
    return built.stdout.strip()


def run_tests(service: Path, tests: Path, expected: Set[str] = frozenset(),
              seconds: float = TIME_LIMIT_SECONDS) -> Run:
    """Run the tests on the service. expected: the tests that have to be in the report."""
    image = build_image()
    with tempfile.TemporaryDirectory() as name:
        work, out = Path(name, "work"), Path(name, "out")
        out.mkdir()
        for source, target in ((service, work / service.name), (tests, work / "tests")):
            fingerprint(source)  # refuses links, which copying would follow
            shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__"))
        ran = (fingerprint(work / service.name), fingerprint(work / "tests"), image)

        container = f"change-check-{uuid.uuid4().hex}"
        try:
            done = subprocess.run(
                ["docker", "run", "--rm", f"--name={container}", *LIMITS,
                 f"--user={os.getuid()}:{os.getgid()}",
                 f"--volume={work}:/work:ro", f"--volume={out}:/out", image,
                 "python", "-m", "pytest", "-q", "-c", "/runner/pytest.ini", "--rootdir=/work",
                 "-p", "promise_labels", "-p", "no:cacheprovider",
                 "--continue-on-collection-errors", "--junitxml=/out/report.xml", "tests"],
                capture_output=True, timeout=seconds)
        except subprocess.TimeoutExpired:
            # Only the docker command has stopped. The container is still running.
            subprocess.run(["docker", "kill", container], capture_output=True)
            return Run(*ran, unfinished=f"it took longer than {seconds:g} seconds")
        return read_report(out / "report.xml", done.returncode, ran, expected)


def read_report(report: Path, exit_code: int, ran: tuple[str, str, str],
                expected: Set[str] = frozenset()) -> Run:
    def unfinished(why: str) -> Run:
        return Run(*ran, unfinished=why)

    if exit_code == OUT_OF_MEMORY:
        return unfinished("it was killed, most likely for using too much memory")
    try:
        cases = list(ET.parse(report).iter("testcase"))
    except (OSError, ET.ParseError):
        return unfinished(f"it left no readable report (exit code {exit_code})")

    seen, failed, not_loaded, promises = set(), set(), set(), {}
    for case in cases:
        file, name = case.get("classname"), case.get("name")
        if case.find("skipped") is not None:
            return unfinished(f"{name} was skipped")
        broken = case.find("failure") is not None or case.find("error") is not None
        if not file:  # a file that can't be loaded is reported by name only
            not_loaded.add(name)
            continue
        test = f"{file}::{name}"
        seen.add(test)
        promises[test] = frozenset(p.get("value") for p in case.iter("property")
                                   if p.get("name") == "promise")
        if broken:
            failed.add(test)

    # None of the tests in a file that no longer loads can pass.
    lost = {t for t in expected - seen if t.split("::")[0] in not_loaded}
    if missing := expected - seen - lost:
        return unfinished(f"{len(missing)} tests are missing from the report")
    if not_loaded and not lost:
        return unfinished(f"{', '.join(sorted(not_loaded))} can't be loaded")
    if not seen | lost:
        return unfinished("it ran no tests")
    if exit_code != (1 if failed or not_loaded else 0):
        return unfinished(f"its exit code, {exit_code}, contradicts its report")
    return Run(*ran, passed=frozenset(seen - failed), failed=frozenset(failed | lost),
               promises=promises)
