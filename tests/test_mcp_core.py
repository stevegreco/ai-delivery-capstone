"""W8-18: what every slice of the MCP server relies on. Tools are called through a real client, in
memory, because what matters is what a client gets and what it is refused. No LLM calls."""

import hashlib
import re
from contextlib import contextmanager
from pathlib import Path

import pytest
from mcp.client import Client
from mcp.extensions.skills.client import SkillsClientExtension
from mcp.server.apps import APP_MIME_TYPE, Apps
from mcp.server.mcpserver import Context, MCPServer
from sqlalchemy import create_engine, text

from delivery_assurance.mcp_server import core, server
from delivery_assurance.readiness import DECISIONS, assess
from delivery_assurance.risk_acceptance import ACCEPTABLE_RULES
from delivery_assurance.traceability import run_sql
from mcp_kit import APPS, drawn, words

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
        assert ticket not in words(shown) and ticket not in str(drawn(shown))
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
        assert words(shown) == f"About T1\n\n{core.NO_VIEW}" and core.TICKET not in (shown.meta or {})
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
    data = drawn(got)["data"]
    assert data["decision"] == rules.decision and f"{release} ({project}): {rules.decision}" in words(got)
    assert len(data["reasons"]) + sum(g["count"] for g in data["rest"]) == len(rules.reasons)
    assert {r["impact"] for r in data["reasons"]} <= {data["main"]}
    assert f"/p/{project}/releases/{release}" in drawn(got)["link"]


@pytest.mark.anyio
async def test_an_unknown_release_says_which_ones_exist():
    async with Client(server.build()) as client:
        got = await client.call_tool("get_readiness", {"release": "R99"})
        assert got.is_error and "R26.10" in words(got)


@pytest.mark.anyio
@pytest.mark.parametrize("url, says", [("postgresql+psycopg://nobody:secret@127.0.0.1:1/none", "Postgres running"),
                                       (None, "DATABASE_URL is not set")])
async def test_a_setup_problem_is_named_without_the_databases_address(monkeypatch, url, says):
    def engine():
        if url is None:
            raise RuntimeError("DATABASE_URL is not set. Copy .env.example to .env.")
        return create_engine(url)
    monkeypatch.setattr(core.web, "engine", engine)
    async with Client(server.build()) as client:
        got = await client.call_tool("list_projects", {})
    assert got.is_error and says in words(got) and "secret" not in words(got)


@pytest.mark.anyio
async def test_an_empty_database_is_named(monkeypatch):
    @contextmanager
    def empty():
        with core.web.engine().connect() as conn:
            conn.execute(text("SET LOCAL search_path TO pg_temp"))      # finds none of the tables
            yield conn
    monkeypatch.setattr(core, "reading", empty)
    async with Client(server.build()) as client:
        got = await client.call_tool("list_projects", {})
    assert got.is_error and "no data yet" in words(got)


LOOKUPS = (("list_projects", {}), ("get_readiness", {"release": "R26.10"}), ("get_coverage", {"release": "R26.10"}),
           ("trace_item", {"item": "REQ-059"}), ("get_change_impact", {}), ("search_evidence", {"question": "p95 latency"}),
           ("get_ai_quality", {}))


@pytest.mark.anyio
async def test_a_lookup_is_a_short_text_and_puts_no_view_in_the_chat():
    async with Client(server.build(), extensions=APPS) as client:
        tools = {t.name: (t.meta or {}).get("ui", {}) for t in (await client.list_tools()).tools}
        for name, args in LOOKUPS:
            got = await client.call_tool(name, args)
            assert not got.is_error and "resourceUri" not in tools[name], name
            assert got.structured_content is None, name      # a host may give the model this instead of the text
            assert len(words(got)) < 10_000, name


@pytest.mark.anyio
async def test_show_draws_what_the_lookup_found_and_tells_the_model_little():
    async with Client(server.build(), extensions=APPS) as client:
        looked = await client.call_tool("get_readiness", {"release": "R26.10"})
        got = await client.call_tool("show", {"what": "readiness", "id": "R26.10"})
        assert drawn(got) == drawn(looked) and len(words(got)) < 400
        missing = await client.call_tool("show", {"what": "coverage"})
        assert missing.is_error and "release" in words(missing)
    async with Client(server.build()) as client:             # a client without views gets the whole answer
        got = await client.call_tool("show", {"what": "readiness", "id": "R26.10"})
        assert words(got) == f"{words(looked)}\n\n{core.NO_VIEW}"


@pytest.mark.anyio
async def test_a_defect_logged_in_another_release_says_that_it_counts_here():
    """A bare R26.11 among the IDs made a model leave the defect out of what blocks R26.10."""
    async with Client(server.build()) as client:
        lines = words(await client.call_tool("get_readiness", {"release": "R26.10"})).splitlines()
    [line] = [x for x in lines if x.startswith("- DEF-0040")]
    assert "Logged in R26.11, and counts here too." in line and line.endswith("[DEF-0040, TC-0056]")


@pytest.mark.anyio
async def test_a_reason_about_a_requirement_names_it_once():
    async with Client(server.build()) as client:
        lines = words(await client.call_tool("get_readiness", {"release": "R26.10"})).splitlines()
    [gap] = [x for x in lines if x.startswith("- REQ-021 ") and "no active test" in x]
    assert gap.startswith("- REQ-021 P1 ")
    assert any(x.startswith("- DEF-0010 · REQ-009 P0 ") for x in lines)


@pytest.mark.anyio
async def test_an_app_without_views_is_told_that_nothing_opened():
    asked = {"release": "R26.10", "rule": "OPEN_S2_DEFECT", "item": "DEF-0040"}
    async with Client(server.build()) as client:
        assert core.NO_VIEW in words(await client.call_tool("show_risk", asked))
        assert core.NO_VIEW in words(await client.call_tool("show_review_queue", {}))
    async with Client(server.build(), extensions=APPS) as client:
        assert core.NO_VIEW not in words(await client.call_tool("show_risk", asked))


def test_a_view_tool_that_could_not_say_so_is_refused():
    with pytest.raises(TypeError, match="needs ctx"):
        core.view_tool(Apps(), "Show")(lambda item: core.reply(item))


@pytest.mark.anyio
async def test_documents_of_another_project_are_refused_not_swapped():
    async with Client(server.build(), extensions=APPS) as client:
        got = await client.call_tool("show", {"what": "documents", "id": "duplicate payments", "project": "SET_A"})
        assert got.is_error and "REFERENCE project only" in words(got)
        assert not (await client.call_tool("show", {"what": "documents", "id": "duplicate payments"})).is_error


@pytest.mark.anyio
async def test_a_blocked_release_says_what_the_rules_would_say_next():
    async with Client(server.build()) as client:
        blocked = words(await client.call_tool("get_readiness", {"release": "R26.10"}))
        open_ = words(await client.call_tool("get_readiness", {"release": "Train-7", "project": "SET_C"}))
    assert "the rules would say REVIEW_REQUIRED, not READY" in blocked and "would say" not in open_


@pytest.mark.anyio
async def test_readiness_lists_one_rules_reasons_on_request():
    async with Client(server.build()) as client:
        got = await client.call_tool("get_readiness", {"release": "R26.10", "rule": "stale_test"})
        assert "TC-0078" in words(got) and "CR-035" in words(got) and "DEF-0010" not in words(got)
        assert (await client.call_tool("get_readiness", {"release": "R26.10", "rule": "NOPE"})).is_error


@pytest.mark.anyio
async def test_the_readiness_skill_is_served_and_says_what_the_rules_do():
    async with Client(server.build(), extensions=[SkillsClientExtension()]) as client:
        [skill] = (await client.extension(SkillsClientExtension).list_skills()).skills
        assert skill.uri == "skill://release-readiness/SKILL.md"
        got = (await client.read_resource(skill.uri)).contents[0].text
    row = {rule: line for line in got.splitlines() if line.startswith("| `")
           for rule in re.findall(r"`([A-Z0-9_]+)`", line.split("|")[1])}
    with core.reading() as conn:
        for key, project in core.web.projects(conn).items():
            for r in run_sql(conn, "releases", project=key):
                for reason in assess(conn, r["release"], key).reasons:
                    effect = {"BLOCKED": "Blocks", "ACCEPTED_RISK": "Blocks", "REVIEW_REQUIRED": "Needs a look",
                              "INFO": "Information"}[reason["impact"]]
                    assert effect in row[reason["rule"]], reason["rule"]
    assert set(DECISIONS) <= set(row)
    assert {rule for rule, line in row.items() if "accepts the risk" in line} == set(ACCEPTABLE_RULES)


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
