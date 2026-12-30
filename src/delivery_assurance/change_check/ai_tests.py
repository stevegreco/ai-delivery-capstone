"""Decides which AI-written tests may count. No AI here.

A test counts only if it names a promise at risk, uses only what the service exports, and passes on the
code before the change. Each one is a file of its own, so a bad test can't take the others with it.
"""

import ast
import shutil
import tempfile
from collections.abc import Sequence, Set
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from delivery_assurance.change_check.runs import run_tests

ALLOWED_IMPORTS = {"pytest", "datetime"}


@dataclass(frozen=True)
class AITest:
    promise: str
    code: str

    @property
    def file(self) -> str:
        """The code with its label. The label comes from the answer's own field."""
        return f"{self.code.rstrip()}\n\nimport pytest\npytestmark = pytest.mark.promise({self.promise!r})\n"


@dataclass(frozen=True)
class ThrownOut:
    test: AITest
    why: str


def exported(service: Path) -> Set[str]:
    """The names in the service's __all__, read without running it."""
    for node in ast.parse((service / "__init__.py").read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "__all__" for t in node.targets):
            return frozenset(ast.literal_eval(node.value))
    raise ValueError(f"{service.name} doesn't say what it exports")


def problem_in(test: AITest, at_risk: Set[str], package: str, names: Set[str]) -> str:
    """Why the test may not run. Empty if it may."""
    if test.promise not in at_risk:
        return f"{test.promise} is not one of the promises at risk"
    try:
        tree = ast.parse(test.code)
    except (SyntaxError, ValueError):
        return "it isn't valid Python"
    tests = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
             and n.name.startswith("test")]
    if len(tests) != 1:
        return f"it has {len(tests)} test functions instead of one"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for name in (alias.name for alias in node.names):
                if name not in ALLOWED_IMPORTS | {package}:
                    return f"it imports {name}"
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module not in ALLOWED_IMPORTS | {package}:
                return f"it imports from {node.module or 'a relative path'}"
            if node.module == package and (hidden := {a.name for a in node.names} - names):
                return f"it uses {', '.join(sorted(hidden))}, which {package} doesn't export"
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_") and not node.attr.startswith("__"):
                return f"it uses {node.attr}, which is internal"
            if isinstance(node.value, ast.Name) and node.value.id == package and node.attr not in names:
                return f"it uses {node.attr}, which {package} doesn't export"
            if node.attr in ("promise", "pytestmark"):
                return "it labels itself with a promise"
    return ""


def sort_out(tests: Sequence[AITest], before: Path, at_risk: Set[str],
             at_once: int) -> tuple[list[AITest], list[ThrownOut]]:
    """The tests that may count, and the others with the reason."""
    names = exported(before)

    def why(test: AITest) -> str:
        if problem := problem_in(test, at_risk, before.name, names):
            return problem
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name, "tests")
            folder.mkdir()
            (folder / "test_ai.py").write_text(test.file)
            run = run_tests(before, folder)
        if run.unfinished:
            return f"it doesn't finish on the code before the change: {run.unfinished}"
        return "it fails on the code before the change" if run.failed else ""

    with ThreadPoolExecutor(at_once) as pool:
        reasons = list(pool.map(why, tests))
    return ([t for t, reason in zip(tests, reasons) if not reason],
            [ThrownOut(t, reason) for t, reason in zip(tests, reasons) if reason])


def add_to(existing: Path, tests: Sequence[AITest], folder: Path) -> None:
    """Fill folder with the existing tests and the AI's."""
    shutil.copytree(existing, folder, ignore=shutil.ignore_patterns("__pycache__"))
    for number, test in enumerate(tests, 1):
        path = folder / f"test_ai_{number}.py"
        if path.exists():
            raise ValueError(f"there is already a test file called {path.name}")
        path.write_text(test.file)
