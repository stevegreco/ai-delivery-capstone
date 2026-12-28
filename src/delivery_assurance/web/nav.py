"""The sidebar: one list. To add a page, add one Link to its group. A page that belongs to a
project starts with /p/{project}, and its link leads to the project being looked at."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Link:
    name: str
    href: str
    icon: str                      # a name in templates/icons.html
    covers: tuple[str, ...] = ()   # other addresses that belong to this entry
    count: str = ""                # a key of `site` (core.page) to show as a number
    counts: str = "waiting"        # what that number counts, for a screen reader

    def at(self, project: str) -> str:
        return self.href.format(project=project)


NAV = [
    ("Release work", [
        Link("Releases", "/p/{project}/releases", "release", covers=("/p/{project}/items", "/summary")),
        Link("Changes", "/p/{project}/changes", "change", count="changes", counts="on record"),
        Link("AI drafts", "/review", "draft", covers=("/draft",), count="waiting"),
        Link("Test agent", "/agent", "run", count="agent_waiting"),
    ]),
    ("Find out", [
        Link("Ask", "/ask", "ask"),
        Link("Traceability", "/p/{project}/traceability", "trace"),
    ]),
    ("System", [
        Link("AI quality", "/quality", "quality", covers=("/review/golden", "/runs")),
        Link("Projects", "/projects", "project"),
    ]),
]


def current(path: str) -> Link | None:
    """The entry a page belongs to: the longest address that starts its path."""
    path = re.sub(r"^/p/[^/]+", "/p/{project}", path)
    found = [(len(start), link) for _, links in NAV for link in links
             for start in (link.href, *link.covers)
             if path == start or path.startswith(start + "/")]
    return max(found, key=lambda f: f[0])[1] if found else None
