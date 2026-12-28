"""The sidebar: one list. To add a page, add one Link to its group."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Link:
    name: str
    href: str
    icon: str                      # a name in templates/icons.html
    covers: tuple[str, ...] = ()   # other addresses that belong to this entry
    count: str = ""                # a key of `site` (core.page) to show as a number


NAV = [
    ("Release work", [
        Link("Releases", "/", "release", covers=("/releases", "/items")),
        Link("AI drafts", "/review", "draft", covers=("/draft",), count="waiting"),
        Link("Test agent", "/agent", "run", count="agent_waiting"),
    ]),
    ("Find out", [
        Link("Ask", "/ask", "ask"),
        Link("Traceability", "/explore", "trace"),
    ]),
    ("System", [
        Link("Golden matches", "/review/golden", "check"),
        Link("Runs and cost", "/runs", "quality"),
    ]),
]


def current(path: str) -> Link | None:
    """The entry a page belongs to: the longest address that starts its path. "/" is only itself."""
    found = [(len(start), link) for _, links in NAV for link in links
             for start in (link.href, *link.covers)
             if path == start or (start != "/" and path.startswith(start + "/"))]
    return max(found, key=lambda f: f[0])[1] if found else None
