"""One tool that puts a view in the chat, for when a person asks to see something.

The lookup tools answer in text. If each drew a view, one question that takes three lookups would
leave three panels in the chat (it did: ADR 0014)."""

from typing import Literal

from mcp.server.apps import Apps, client_supports_apps
from mcp.server.mcpserver import Context
from mcp.types import TextContent

from delivery_assurance.mcp_server.core import REFERENCE, Refused, answers, view_tool

# what -> the lookup tool, and which of its arguments id fills
OPENS = {"projects": ("list_projects", None), "readiness": ("get_readiness", "release"),
         "coverage": ("get_coverage", "release"), "record": ("trace_item", "item"),
         "changes": ("get_change_impact", "change"), "documents": ("search_evidence", "question")}
OPTIONAL = ("projects", "changes")
NO_PROJECT = ("projects", "documents")


def view_tools(apps: Apps) -> None:
    @view_tool(apps, "Show it in the chat")
    def show(what: Literal["projects", "readiness", "coverage", "record", "changes", "documents"], ctx: Context,
             id: str = "", project: str = "REFERENCE"):
        """Put one view in the chat, when the person asks to see something. To look something up, call the get_
        tools, trace_item or search_evidence instead: they answer you and show nothing.
        what, and its id: projects (none), readiness or coverage (a release, R26.10), record (any record ID,
        REQ-059), changes (none, or a change ID), documents (a question). Works for every project, except
        documents. For the review queue, a draft, a risk or a test run, call its own show_ tool."""
        tool, argument = OPENS[what]
        if not id.strip() and what not in OPTIONAL:
            raise Refused(f"To show {what}, give id: the {argument}.")
        if what == "documents" and project.strip().upper() != REFERENCE:
            raise Refused(f"Document search covers the {REFERENCE} project only, not {project}.")
        args = {argument: id} if argument and id.strip() else {}
        got = answers[tool](**args, **({} if what in NO_PROJECT else {"project": project}))
        if got.is_error or not client_supports_apps(ctx):      # the whole answer: nobody sees a view
            return got
        first = got.content[0].text.partition("\n")[0]
        note = f"{first}\n\nThe person sees this in a view now. Don't repeat it: add one or two sentences at most."
        return got.model_copy(update={"content": [TextContent(type="text", text=note)]})
