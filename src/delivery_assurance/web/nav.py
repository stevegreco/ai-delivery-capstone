"""The sidebar: one list. To add a page, add one Link to its group. A page that belongs to a
project starts with /p/{project}, and its link leads to the project being looked at."""

import re
from dataclasses import dataclass
from urllib.parse import quote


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
        Link("Extracted requirements", "/extraction", "ai"),
        Link("Document conflicts", "/conflicts", "warn"),
    ]),
    ("System", [
        Link("AI quality", "/quality", "quality", covers=("/review/golden", "/runs")),
        Link("Projects", "/projects", "project"),
    ]),
]


# Records page -> the same thing in the Guided view (W8-17). {at} is the release looked at.
GUIDED = [(re.compile(pattern), to) for pattern, to in [
    (r"/review/(T?\d+)", "{at}/decide/{0}"),
    (r"/review/history", "{at}/decisions"),
    (r"/quality", "{at}/trust"),
    (r"/p/[^/]+/changes", "{at}/changes"),
    (r"/p/[^/]+/changes/([^/]+)", "{at}/changes/{0}"),
    (r"/p/[^/]+/items/(AC-[^/]+|[^/]+-AC\d+)", "{at}/trail/{0}"),
    (r"/agent", "{at}/agent"),
    (r"/agent/(\d+)", "{at}/agent/{0}"),
    (r"/draft/runs/(\d+)", "{at}/runs/{0}"),
    (r"/draft/(ac|test)/([^/]+)", "{at}/draft/{0}/{1}"),
]]


def guided_href(path: str, project: str, release: str) -> str:
    """Where the switch in the sidebar leads: the same thing in Guided, else the release, else the
    list of releases."""
    start = f"/guided/p/{project}"
    at = f"{start}/{quote(release, safe='')}" if release else start
    if release:
        for pattern, to in GUIDED:
            if found := pattern.fullmatch(path):
                return to.format(*(quote(g, safe="") for g in found.groups()), at=at)
    return at


def current(path: str) -> Link | None:
    """The entry a page belongs to: the longest address that starts its path."""
    path = re.sub(r"^/p/[^/]+", "/p/{project}", path)
    found = [(len(start), link) for _, links in NAV for link in links
             for start in (link.href, *link.covers)
             if path == start or path.startswith(start + "/")]
    return max(found, key=lambda f: f[0])[1] if found else None
