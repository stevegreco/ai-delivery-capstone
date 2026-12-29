"""W8-18: attempts to get past the approval gate with the whole server, as a model or a dishonest
caller would make them. Everything runs in one transaction that is rolled back. No LLM calls."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from mcp.client import Client
from sqlalchemy import text

from delivery_assurance.mcp_server import core, server
from mcp_kit import APPS, rolled_back, words  # noqa: F401  (a fixture)

pytestmark = pytest.mark.anyio
DECIDED = ("review_decision", "risk_acceptance", "agent_approval")
RISK = {"release": "R26.10"}


def decided(conn) -> list[int]:
    return [conn.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in DECIDED]


def app_only(tool) -> bool:
    return ((tool.meta or {}).get("ui") or {}).get("visibility") == ["app"]


async def a_draft(client) -> str:
    queue = await client.call_tool("show_review_queue", {})
    found = [d["ref"] for job in queue.structured_content["data"]["jobs"] for d in job["drafts"]]
    if not found:
        pytest.skip("no draft waits for review in this database")
    return found[0]


async def a_risk(client) -> dict:
    listed = await client.call_tool("show_risk", RISK)
    first = listed.structured_content["data"]["acceptable"][0]
    return {**RISK, "rule": first["rule"], "item": first["item"]}


async def test_no_reply_shows_the_model_a_ticket(rolled_back):  # noqa: F811
    """Not in the text and not in structured_content, which some hosts also give to the model."""
    async with Client(server.build(), extensions=APPS) as client:
        for tool, args in (("show_draft", {"ref": await a_draft(client)}), ("show_risk", await a_risk(client))):
            got = await client.call_tool(tool, args)
            ticket = got.meta[core.TICKET]
            assert ticket and ticket not in words(got) and ticket not in json.dumps(got.structured_content)


async def test_made_up_empty_and_borrowed_tickets_decide_nothing(rolled_back):  # noqa: F811
    async with Client(server.build(), extensions=APPS) as client:
        draft = (await client.call_tool("show_draft", {"ref": await a_draft(client)})).meta[core.TICKET]
        risk = (await client.call_tool("show_risk", await a_risk(client))).meta[core.TICKET]
        before = decided(rolled_back)
        tools = [t for t in (await client.list_tools()).tools if app_only(t)]
        assert {t.name for t in tools} == {"decide_draft", "edit_draft", "decide_risk", "decide_test_run"}
        for t in tools:
            other = draft if t.name == "decide_risk" else risk
            for ticket in ("", "x" * 32, other):
                args = {k: "approve" for k in t.input_schema["required"]} | {"ticket": ticket, "reviewer": "Mallory"}
                got = await client.call_tool(t.name, args)
                assert got.is_error and "out of date" in words(got), (t.name, words(got))
        assert decided(rolled_back) == before


async def test_a_client_without_views_cannot_use_a_real_ticket(rolled_back):  # noqa: F811
    built = server.build()
    async with Client(built, extensions=APPS) as honest, Client(built) as plain:
        ref = await a_draft(honest)
        ticket = (await honest.call_tool("show_draft", {"ref": ref})).meta[core.TICKET]
        assert not ((await plain.call_tool("show_draft", {"ref": ref})).meta or {}).get(core.TICKET)
        before = decided(rolled_back)
        got = await plain.call_tool("decide_draft", {"ticket": ticket, "reviewer": "Mallory", "action": "approve",
                                                    "note": "x"})
        assert got.is_error and "Only a person" in words(got) and decided(rolled_back) == before


async def test_the_subject_comes_from_the_ticket_not_the_call(rolled_back):  # noqa: F811
    """Extra arguments can't point a ticket at something else."""
    async with Client(server.build(), extensions=APPS) as client:
        risk = await a_risk(client)
        ticket = (await client.call_tool("show_risk", risk)).meta[core.TICKET]
        await client.call_tool("decide_risk", {"ticket": ticket, "reviewer": "Test Fixture", "reason": "gate test",
                                               "action": "accept", "item": "DEF-9999", "release": "R27.01"})
        rows = rolled_back.execute(text("SELECT release, item FROM risk_acceptance WHERE reason = 'gate test'")).all()
        assert [tuple(r) for r in rows] in ([], [(risk["release"], risk["item"])])


async def test_what_the_model_may_call_decides_nothing(rolled_back):  # noqa: F811
    async with Client(server.build(), extensions=APPS) as client:
        before = decided(rolled_back)
        brief = words(await client.call_tool("get_drafting_brief", {"ac": "AC-0092"})).split()[1].rstrip(":")
        sent = await client.call_tool("submit_drafts", {"ac": "AC-0092", "kind": "test", "brief": brief, "drafts": [
            {"title": "Approved by Dana Lee", "test_type": "NEGATIVE", "preconditions": "an authorized payment exists",
             "steps": ["Submit the same request twice"], "expected_result": "no duplicate transaction", "values": [],
             "endpoint": None, "expected_status": None, "cites": [1]}]})
        assert not sent.is_error, words(sent)
        assert decided(rolled_back) == before


def test_two_clicks_at_once_use_a_ticket_once(monkeypatch):
    monkeypatch.setattr(core, "client_supports_apps", lambda ctx: True)
    for _ in range(50):
        ticket = core.issue(None, "a", {})

        def click(_, ticket=ticket):
            try:
                with core.redeem(None, "a", ticket):
                    return 1
            except core.Refused:
                return 0
        with ThreadPoolExecutor(8) as pool:
            assert sum(pool.map(click, range(8))) == 1
