"""What every slice shares: how a tool replies, the ticket behind a decision, and where data comes from."""

import json
import os
import secrets
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from functools import wraps
from inspect import signature
from threading import Lock
from typing import Any
from urllib.parse import quote

from mcp.server.apps import Apps, client_supports_apps
from mcp.server.mcpserver import Context
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from psycopg.errors import InvalidSchemaName, UndefinedTable
from sqlalchemy import Connection
from sqlalchemy.exc import OperationalError, ProgrammingError

from delivery_assurance.traceability import run_sql
from delivery_assurance.web import core as web

VIEW = "ui://delivery-assurance/app.html"
REFERENCE = web.PROJECT             # drafting, review and test runs work on this project only
# Keys in a result's _meta, which hosts pass to the view and not to the model.
TICKET = "delivery-assurance/ticket"
DRAWN = "delivery-assurance/view"       # {"view": its name, "link": the web app, "data": what it draws}

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)

CLIENT = "mcp-client"        # llm_call.provider when the user's own assistant did the writing
NO_VIEW = ("This app can't show views, so nothing was opened. A person who wants to see it or decide has to use the "
           "web app.")


class Refused(Exception):
    """Nothing was written. The message says why, in words for the person."""


# --- The database: the web app's engine, so both use the same tables and rules -----------

def reading() -> AbstractContextManager[Connection]:
    return web.engine().connect()


def writing() -> AbstractContextManager[Connection]:
    """One transaction: committed at the end of the block, or nothing at all."""
    return web.engine().begin()


def project_of(conn: Connection, key: str) -> web.Project:
    found = web.projects(conn)
    if (project := found.get(key.strip().upper())) is None:
        raise Refused(f"There is no project {key}. The projects are {', '.join(found)}.")
    return project


def release_of(conn: Connection, release: str, project: str) -> str:
    names = [r["release"] for r in run_sql(conn, "releases", project=project)]
    found = next((n for n in names if n.lower() == release.strip().lower()), None)
    if found is None:
        raise Refused(f"{project} has no release {release}. Its releases are {', '.join(names) or 'none'}.")
    return found


def app_url(path: str, project: str | None = None) -> str:
    """The same thing in the web app. A path about one project's records needs its project."""
    base = os.environ.get("ASSURANCE_APP_URL", "http://localhost:8000").rstrip("/")
    return base + (f"/p/{quote(project)}" if project else "") + quote(path, safe="/?=&%")


# --- Replies ------------------------------------------------------------------------------

def plain(value: Any) -> Any:
    """Rows, dataclasses and dates as JSON values."""
    if is_dataclass(value) and not isinstance(value, type):
        return plain(asdict(value))
    if isinstance(value, dict) or hasattr(value, "keys"):
        return {str(k): plain(value[k]) for k in value.keys()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [plain(v) for v in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return float(value) if isinstance(value, Decimal) else value


def reply(text: str, view: str | None = None, data: dict | None = None, *, link: str | None = None,
          ticket: str | None = None) -> CallToolResult:
    """text is all the model gets: short, complete on its own, with the IDs behind each fact. view and
    data are what a view draws. They travel in _meta and not in structured_content, because a host may
    give the model structured_content instead of the text, and then the model loses the text's rules."""
    return CallToolResult(
        content=[TextContent(type="text", text=text + (f"\n\nIn the web app: {link}" if link else ""))],
        _meta={**({DRAWN: {"view": view, "link": link, "data": plain(data or {})}} if view else {}),
               **({TICKET: ticket} if ticket else {})} or None)


def setup_problem(error: Exception) -> str | None:
    """What is wrong with the setup, if that is why a tool failed. Never quotes the error, which can
    hold the database's address."""
    if isinstance(error, OperationalError):
        problem = "The database doesn't answer. Is Postgres running, and is the port in .env right?"
    elif isinstance(error, ProgrammingError) and isinstance(error.orig, (UndefinedTable, InvalidSchemaName)):
        problem = "The database has no data yet, or was loaded by an older version of the app."
    elif isinstance(error, RuntimeError) and "DATABASE_URL" in str(error):
        problem = "DATABASE_URL is not set: there is no .env in the folder the server runs from."
    else:
        return None
    return f"{problem} See docs/connect-claude.md in the project."


def refusals(tool: Callable[..., CallToolResult]) -> Callable[..., CallToolResult]:
    """A refusal is a reply that says why, for the model and the view. So is a setup problem. Other
    errors stay errors."""
    @wraps(tool)
    def answer(*args, **kwargs) -> CallToolResult:
        try:
            return tool(*args, **kwargs)
        except Refused as e:
            why = str(e)
        except Exception as e:
            if (why := setup_problem(e)) is None:
                raise
        return CallToolResult(content=[TextContent(type="text", text=why)], is_error=True)
    return answer


def view_tool(apps: Apps, title: str, *, annotations: ToolAnnotations = READ) -> Callable:
    """A tool the model may call that puts a view in the chat, every time. Only for what a person asked
    to see or has to decide: a lookup is a text_tool."""
    def add(fn: Callable[..., CallToolResult]) -> Callable:
        if "ctx" not in signature(fn).parameters:       # no_view_said would have no client to ask
            raise TypeError(f"{fn.__name__} needs ctx: Context")
        return apps.tool(resource_uri=VIEW, title=title, annotations=annotations,
                         structured_output=False)(no_view_said(refusals(fn)))
    return add


def no_view_said(tool: Callable[..., CallToolResult]) -> Callable[..., CallToolResult]:
    """In an app without views, says so. Without this a model told a person that it had opened one."""
    @wraps(tool)
    def answer(*args, **kwargs) -> CallToolResult:
        got, ctx = tool(*args, **kwargs), kwargs["ctx"]
        if got.is_error or client_supports_apps(ctx):
            return got
        text = f"{got.content[0].text}\n\n{NO_VIEW}"
        return got.model_copy(update={"content": [TextContent(type="text", text=text)]})
    return answer


def decision_tool(apps: Apps, title: str) -> Callable:
    """A tool only the view may call, for a person's click. Its function must redeem a ticket."""
    return lambda fn: apps.tool(resource_uri=VIEW, visibility=["app"], title=title, annotations=WRITE,
                                structured_output=False)(refusals(fn))


def text_tool(server, title: str, *, annotations: ToolAnnotations = READ) -> Callable:
    """A tool that answers in text and puts nothing in the chat. A view may call it too, and draw the
    data in its reply in place."""
    def add(fn: Callable[..., CallToolResult]) -> Callable:
        answers[fn.__name__] = answer = refusals(fn)
        return server.tool(title=title, annotations=annotations, structured_output=False,
                           meta={"ui": {"visibility": ["model", "app"]}})(answer)
    return add


answers: dict[str, Callable[..., CallToolResult]] = {}      # every text tool by name, for show.py


# --- Tickets ------------------------------------------------------------------------------

# The host keeps decision tools from the model. That is the host's promise, so the server adds its
# own check: a decision needs the ticket sent with the view the person is looking at. It travels in
# the result's _meta, which hosts pass to the view and not to the model. It names one item and what
# was on screen, and works once. Kept in memory: after a restart, the person opens the item again.
_tickets: dict[str, tuple[str, str]] = {}
_lock = Lock()
MOST = 500


def issue(ctx: Context, action: str, subject: dict) -> str | None:
    """A ticket for one kind of decision on one thing, as it is now. None: this client can't show a
    view, so nobody could click, and the model must not be handed the ticket."""
    if not client_supports_apps(ctx):
        return None
    ticket = secrets.token_urlsafe(24)
    with _lock:
        while len(_tickets) >= MOST:
            _tickets.pop(next(iter(_tickets)))
        _tickets[ticket] = (action, json.dumps(plain(subject)))
    return ticket


@contextmanager
def redeem(ctx: Context, action: str, ticket: str) -> Iterator[dict]:
    """with redeem(...) as subject: what the ticket was issued for. It comes from here, never from
    the call. Refuses a client without views, an unknown or used ticket, and one for another kind of
    decision. If the block refuses, nothing was written and the ticket still works, so the person can
    add the missing note and click again."""
    if not client_supports_apps(ctx):
        raise Refused("Only a person can decide this, in the view. This client can't show one. "
                      "Use the web app instead.")
    with _lock:
        kind, subject = _tickets.get(ticket, (None, ""))
        if kind == action:
            del _tickets[ticket]        # a second click finds nothing
    if kind != action:
        raise Refused("This view is out of date, so nothing was recorded. Open the item again.")
    try:
        yield json.loads(subject)
    except Refused:
        with _lock:
            _tickets[ticket] = (kind, subject)
        raise


def person(name: str) -> str:
    """The name typed in the view. A claim, not a login, as in the web app."""
    if not (name := " ".join(name.split())):
        raise Refused("Enter your name, so the decision is on record as yours.")
    return name
