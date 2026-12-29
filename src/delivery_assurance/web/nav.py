"""The sidebar: five entries, and the rest under "More" (W8-29). A page that belongs to a project
starts with /p/{project}, and its link leads to the project being looked at."""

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
    Link("Releases", "/p/{project}/releases", "release", covers=("/summary",)),
    Link("Requirements", "/p/{project}/traceability", "trace", covers=("/p/{project}/items",)),
    Link("Changes", "/p/{project}/changes", "change", count="changes", counts="on record"),
    Link("Review", "/review", "draft", covers=("/draft",), count="waiting"),
    Link("Ask", "/ask", "ask"),
]
# Under "More": not needed every day.
MORE = [
    Link("Test agent", "/agent", "run", count="agent_waiting"),
    Link("AI quality", "/quality", "quality", covers=("/review/golden", "/runs")),
    Link("Extracted requirements", "/extraction", "ai"),
    Link("Document conflicts", "/conflicts", "warn"),
    Link("Projects", "/projects", "project"),
]


def current(path: str) -> Link | None:
    """The entry a page belongs to: the longest address that starts its path."""
    path = re.sub(r"^/p/[^/]+", "/p/{project}", path)
    found = [(len(start), link) for link in NAV + MORE
             for start in (link.href, *link.covers)
             if path == start or path.startswith(start + "/")]
    return max(found, key=lambda f: f[0])[1] if found else None
