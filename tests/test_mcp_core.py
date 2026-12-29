"""W8-18: what every slice of the MCP server relies on. Tools are called through a real client, in
memory, because what matters is what a client gets and what it is refused. No LLM calls."""

import hashlib
import re
from pathlib import Path

import pytest
from mcp.client import Client
from mcp.server.apps import APP_MIME_TYPE, Apps
from mcp.server.mcpserver import Context, MCPServer

from delivery_assurance.mcp_server import core, server
from delivery_assurance.readiness import assess
from mcp_kit import APPS, words

ROOT = Path(__file__).parents[1]


def small() -> MCPServer:
    """A server with one view tool and the decision it leads to."""
    apps = Apps()
    apps.add_html_resource(core.VIEW, "<!doctype html>")

    @core.view_tool(apps, "Show")
    def show(item: str, ctx: Context):
        return core.reply(f"About {item}", "thing", {"item": item}, ticket=core.issue(ctx, "decide", {"item": item}))

    @core.decision_tool(apps, "Decide")
    def decide(ticket: str, reviewer: str, ctx: Context):
        with core.redeem(ctx, "decide", ticket) as subject:
            return core.reply(f"{core.person(reviewer)} decided {subject['item']}")

    @core.decision_tool(apps, "Another")
    def other(ticket: str, ctx: Context):
        with core.redeem(ctx, "other", ticket) as subject:
            return core.reply(str(subject))

    return MCPServer("small", extensions=[apps])


@pytest.mark.anyio
async def test_a_ticket_lets_one_person_decide_once():
    async with Client(small(), extensions=APPS) as client:
        shown = await client.call_tool("show", {"item": "T1"})
        ticket = shown.meta[core.TICKET]
        assert ticket not in words(shown) and ticket not in str(shown.structured_content)
        done = await client.call_tool("decide", {"ticket": ticket, "reviewer": " Dana  Lee "})
        assert words(done) == "Dana Lee decided T1"
        again = await client.call_tool("decide", {"ticket": ticket, "reviewer": "Dana Lee"})
        assert again.is_error and "out of date" in words(again)


@pytest.mark.anyio
async def test_a_refused_decision_can_be_corrected_and_sent_again():
    async with Client(small(), extensions=APPS) as client:
        ticket = (await client.call_tool("show", {"item": "T1"})).meta[core.TICKET]
        refused = await client.call_tool("decide", {"ticket": ticket, "reviewer": " "})
        assert refused.is_error and "Enter your name" in words(refused)
        assert not (await client.call_tool("decide", {"ticket": ticket, "reviewer": "Dana"})).is_error


@pytest.mark.anyio
async def test_a_client_without_views_gets_no_ticket_and_cannot_use_one():
    app = small()
    async with Client(app, extensions=APPS) as client:
        ticket = (await client.call_tool("show", {"item": "T1"})).meta[core.TICKET]
    async with Client(app) as client:
        shown = await client.call_tool("show", {"item": "T1"})
        assert words(shown) == "About T1" and core.TICKET not in (shown.meta or {})
        for guess in (ticket, "", "made-up"):
            refused = await client.call_tool("decide", {"ticket": guess, "reviewer": "Dana Lee"})
            assert refused.is_error and "Only a person" in words(refused)


@pytest.mark.anyio
async def test_a_ticket_is_only_good_for_its_own_kind_of_decision():
    async with Client(small(), extensions=APPS) as client:
        ticket = (await client.call_tool("show", {"item": "T1"})).meta[core.TICKET]
        assert (await client.call_tool("other", {"ticket": ticket})).is_error
        assert not (await client.call_tool("decide", {"ticket": ticket, "reviewer": "Dana"})).is_error


@pytest.mark.anyio
async def test_every_decision_tool_is_hidden_from_the_model_and_takes_a_ticket():
    async with Client(server.build(), extensions=APPS) as client:
        tools = (await client.list_tools()).tools
        for tool in tools:
            visibility = ((tool.meta or {}).get("ui") or {}).get("visibility")
            asks_for_ticket = "ticket" in tool.input_schema["properties"]
            assert asks_for_ticket == (visibility == ["app"]), tool.name
            assert tool.description and tool.annotations, tool.name
        page = (await client.read_resource(core.VIEW)).contents[0]
        assert page.mime_type == APP_MIME_TYPE and page.text.startswith("<!doctype html>")


@pytest.mark.anyio
@pytest.mark.parametrize("project, release", [("REFERENCE", "R26.10"), ("SET_A", "R24.11"), ("SET_B", "RC-2026.10"),
                                              ("SET_C", "Train-7")])
async def test_readiness_is_the_rules_answer_for_every_project(project, release):
    with core.reading() as conn:
        rules = assess(conn, release, project)
    async with Client(server.build(), extensions=APPS) as client:
        got = await client.call_tool("get_readiness", {"release": release.lower(), "project": project.lower()})
    data = got.structured_content["data"]
    assert data["decision"] == rules.decision and f"{release} ({project}): {rules.decision}" in words(got)
    assert sum(len(g["rows"]) for g in data["groups"]) == len(rules.reasons)
    assert f"/p/{project}/releases/{release}" in got.structured_content["link"]


@pytest.mark.anyio
async def test_an_unknown_release_says_which_ones_exist():
    async with Client(server.build()) as client:
        got = await client.call_tool("get_readiness", {"release": "R99"})
        assert got.is_error and "R26.10" in words(got)


def test_the_built_view_matches_its_source():
    """Fails after a change in mcp_app/src: run `pnpm --dir mcp_app build` and commit app.html."""
    at = ROOT / "mcp_app"
    names = sorted([p.relative_to(at).as_posix() for p in (at / "src").rglob("*") if p.is_file()]
                   + ["build.js", "pnpm-lock.yaml"])
    digest = hashlib.sha256()
    for name in names:
        digest.update(f"{name}\n".encode() + (at / name).read_bytes())
    built = server.APP_HTML.read_text(encoding="utf-8")
    assert re.search(r"source:(\w+)", built)[1] == digest.hexdigest()
