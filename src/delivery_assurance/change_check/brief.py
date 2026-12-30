"""What the AI is shown about a change: everything a reviewer would have, and nothing else.

Both AI methods get the same text, so a difference in score comes from the method. This is the only
place that reads files for a prompt, and it reads only the ones named here.
"""

from collections.abc import Set
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Brief:
    text: str
    promise_ids: Set[str]


def read_brief(service: Path, tests: Path, promises: Path, change: Path, promise_ids: Set[str]) -> Brief:
    """service: the service's folder without the change. change: a folder with a patch and a description."""
    parts = [("promises", promises.read_text())]
    parts += [(f'file_before_change path="{service.name}/{path.relative_to(service).as_posix()}"',
               path.read_text()) for path in sorted(service.rglob("*.py"))]
    parts += [(f'existing_tests path="{path.name}"', path.read_text())
              for path in sorted(tests.glob("test_*.py"))]
    parts += [("author_description", (change / "description.md").read_text()),
              ("patch", (change / "change.patch").read_text())]
    return Brief("\n\n".join(f"<{tag}>\n{text.strip()}\n</{tag.split()[0]}>" for tag, text in parts),
                 frozenset(promise_ids))
