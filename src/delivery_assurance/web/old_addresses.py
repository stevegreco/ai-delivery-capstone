"""Addresses of the Guided view and the release story, which W8-29 folded into the one app.

A bookmark, or a link in an old document, opens the page that shows the same thing now. Every target is
an address of this app, built here from the parts of the old one.
"""

from urllib.parse import quote, urlencode

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

router = APIRouter(include_in_schema=False)


@router.get("/guided")
@router.get("/story")
def front_door():
    return RedirectResponse("/")


@router.get("/guided/p/{project}")
@router.get("/story/p/{project}")
def project_page(project: str):
    return RedirectResponse(f"/p/{quote(project, safe='')}/releases")


@router.get("/story/p/{project}/{release}")
@router.get("/story/p/{project}/{release}/{requirement}")
def story(project: str, release: str, requirement: str = ""):
    if not requirement:
        return RedirectResponse(address(project, "releases", release))
    return RedirectResponse(f"{address(project, 'items', requirement)}?{urlencode({'release': release})}")


@router.get("/guided/p/{project}/{release}")
@router.get("/guided/p/{project}/{release}/{rest:path}")
def guided(request: Request, project: str, release: str, rest: str = ""):
    return RedirectResponse(now_at(project, release, rest.strip("/").split("/"), dict(request.query_params)))


def now_at(project: str, release: str, path: list[str], asked: dict) -> str:
    """Where one Guided page went. One that has no page of its own any more opens its release."""
    on_release = address(project, "releases", release)
    match path:
        case ["decide", ref]:
            return "/review/" + quote(ref, safe="")
        case ["draft", kind, ac]:
            return f"/draft/{quote(kind, safe='')}/{quote(ac, safe='')}"
        case ["runs", run, *_]:
            return "/draft/runs/" + quote(run, safe="")
        case ["risk", rule, *item] if item:
            return f"{on_release}/risk/{quote(rule, safe='')}/{quote('/'.join(item))}"
        case ["decisions"]:
            return on_release + "#decided"
        case ["trail", item]:
            return address(project, "items", item)
        case ["changes"]:
            return f"/p/{quote(project, safe='')}/changes"
        case ["changes", change]:
            return address(project, "changes", change)
        case ["ask"]:
            return "/ask" + (f"?{urlencode({'q': asked['q']})}" if asked.get("q") else "")
        case ["trust"]:
            return "/quality"
        case ["agent"]:
            return "/agent" + (f"?{urlencode({'requirement': asked['requirement']})}" if asked.get("requirement") else "")
        case ["agent", run]:
            return "/agent/" + quote(run, safe="")
    return on_release


def address(project: str, kind: str, name: str) -> str:
    return f"/p/{quote(project, safe='')}/{kind}/{quote(name, safe='')}"
