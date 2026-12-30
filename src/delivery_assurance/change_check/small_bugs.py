"""Breaks copies of the service on purpose, to find out whether a test would notice.

Four fixed edits, one at a time and without AI:

    edge      <= becomes <            the value at the limit is treated differently
    opposite  <= becomes >            a comparison is reversed
    limit     14 becomes 15 or 13     a whole number moves by one
    check     an `if` never runs      a check is removed
"""

import ast
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

EDGE = {ast.LtE: ast.Lt, ast.Lt: ast.LtE, ast.Gt: ast.GtE, ast.GtE: ast.Gt}
OPPOSITE = {ast.LtE: ast.Gt, ast.Gt: ast.LtE, ast.Lt: ast.GtE, ast.GtE: ast.Lt,
            ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
            ast.In: ast.NotIn, ast.NotIn: ast.In}


@dataclass(frozen=True)
class SmallBug:
    file: str  # relative to the service's folder
    line: int
    kind: str
    before: str
    after: str
    source: str       # the whole file with the bug in it
    on_changed_line: bool

    def __str__(self) -> str:
        return f"{self.file}:{self.line} {self.before} -> {self.after}"


def make_small_bugs(before: Path, after: Path) -> list[SmallBug]:
    """Every small bug in the service after a change. before: the service without the change."""
    bugs = []
    for path in sorted(after.rglob("*.py")):
        file = path.relative_to(after).as_posix()
        text = path.read_text()
        old = before / file
        changed = changed_lines(old.read_text() if old.exists() else "", text)
        bugs += [SmallBug(file, first, kind, was, now, source,
                          not changed.isdisjoint(range(first, last + 1)))
                 for kind, first, last, was, now, source in edits(text)]
    return bugs


def changed_lines(old: str, new: str) -> set[int]:
    """The lines of new that aren't in old. A deleted line leaves nothing to report."""
    matcher = SequenceMatcher(None, old.splitlines(), new.splitlines(), autojunk=False)
    return {line + 1 for tag, _, _, start, end in matcher.get_opcodes() if tag != "equal"
            for line in range(start, end)}


def edits(text: str) -> Iterator[tuple[str, int, int, str, str, str]]:
    """Each edit's kind, first and last line, the code before and after it, and the new file."""
    tree = ast.parse(text)

    def edit(kind: str, node: ast.expr, change, undo):
        was = ast.unparse(node)
        change()
        result = kind, node.lineno, node.end_lineno, was, ast.unparse(node), ast.unparse(tree)
        undo()
        return result

    for node in list(ast.walk(tree)):
        if isinstance(node, ast.Compare):
            for i, op in enumerate(node.ops):
                for kind, swaps in (("edge", EDGE), ("opposite", OPPOSITE)):
                    if swap := swaps.get(type(op)):
                        yield edit(kind, node, lambda: node.ops.__setitem__(i, swap()),
                                   lambda: node.ops.__setitem__(i, op))
        elif isinstance(node, ast.Constant) and type(node.value) is int:
            number = node.value
            for moved in (number + 1, number - 1):
                yield edit("limit", node, lambda: setattr(node, "value", moved),
                           lambda: setattr(node, "value", number))
        elif isinstance(node, ast.If):
            test = node.test
            node.test = ast.Constant(False)
            source = ast.unparse(tree)
            node.test = test
            yield "check", test.lineno, test.end_lineno, f"if {ast.unparse(test)}", "removed", source
