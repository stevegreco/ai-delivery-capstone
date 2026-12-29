"""W8-18: projects, coverage and the trail in Claude give the web app's answers, for every project."""

import re
from collections import Counter
from types import SimpleNamespace

import pytest
from mcp.client import Client

from delivery_assurance.mcp_server import core, records, server
from delivery_assurance.readiness import assess
from delivery_assurance.traceability import ac_gaps, requirement_gaps, run_sql
from delivery_assurance.web import app as web_app, items, requirement
from mcp_kit import APPS, drawn, words

RELEASES = [("REFERENCE", "R26.10"), ("REFERENCE", "R26.11"), ("SET_A", "R24.11"), ("SET_B", "RC-2026.10"),
            ("SET_C", "Train-7"), ("SET_C", "Train-8"), ("DEMO", "D27.01")]


async def call(tool: str, **arguments):
    async with Client(server.build(), extensions=APPS) as client:
        return await client.call_tool(tool, arguments)


@pytest.mark.anyio
async def test_every_project_and_release_is_listed_with_the_rules_decision():
    got = await call("list_projects")
    listed = {(p["key"], r["release"]): r for p in drawn(got)["data"]["projects"] for r in p["releases"]}
    with core.reading() as conn:
        assert {p["key"] for p in drawn(got)["data"]["projects"]} == set(core.web.projects(conn))
        assert set(listed) == {(key, r["release"]) for key in core.web.projects(conn)
                               for r in run_sql(conn, "releases", project=key)}
        for (project, release), shown in listed.items():
            rules = assess(conn, release, project)
            assert shown["decision"] == rules.decision
            assert shown["counts"] == Counter(r["impact"] for r in rules.reasons)
            assert shown["covered"] == sum(p["covered"] for p in web_app.coverage(conn, release, project))
            assert f"- {release}: {rules.decision}" in words(got)


@pytest.mark.anyio
@pytest.mark.parametrize("project, release", RELEASES)
async def test_coverage_is_what_the_web_page_shows(project, release, monkeypatch):
    """The web page's own function runs, and what it hands its template is compared with the reply."""
    page = {}
    monkeypatch.setattr(web_app, "page", lambda request, name, conn, **context: page.update(context))
    with core.reading() as conn:
        web_app.release_coverage(None, release, project, conn)
        gaps, acs = requirement_gaps(conn, release, project), ac_gaps(conn, release, project)
    got = await call("get_coverage", release=release.lower(), project=project.lower())
    data = drawn(got)["data"]
    assert data["by_priority"] == page["by_priority"] and data["decision"] == page["result"].decision
    for part in ("blocking", "others"):
        assert [(r["requirement"], r["what"], r["more"]) for r in data[part]] == \
               [(r.requirement, r.what, r.more) for r in page[part]]
    for part in ("approved", "drafts"):
        assert data[part] == core.plain(page[part])
    for part in ("inactive", "orphans"):
        assert [t["test"] for t in data[part]] == [t["test"] for t in page[part]]
    assert len(data["blocking"]) + len(data["others"]) == len(gaps) == data["in_scope"] - data["covered"]
    assert sum(len(g["criteria"]) for g in data["approved"] + data["drafts"]) == len(acs)
    assert f"{data['covered']} of {data['in_scope']} requirements" in words(got)
    assert all(g["requirement"] in words(got) for g in gaps)
    assert drawn(got)["link"].endswith(f"/p/{project}/releases/{release}/coverage")


@pytest.mark.anyio
async def test_the_text_alone_says_why_a_requirement_is_not_covered():
    text = words(await call("trace_item", item="req-059"))
    assert "REQ-059 is not covered" in text and "TC-0081 (needs review)" in text
    assert "link TR-00081 ACTIVE, does not count as coverage; latest run: PASS in EX-00240 (R27.01, 2026-10-06" in text
    assert "AC-0185 APPROVED" in text and "no test linked" in text


@pytest.mark.anyio
@pytest.mark.parametrize("project", ["REFERENCE", "SET_A", "SET_B", "SET_C", "DEMO"])
async def test_a_trail_exists_for_every_kind_and_agrees_with_coverage(project):
    with core.reading() as conn:
        first = {kind: conn.exec_driver_sql(
            f"SELECT min(x.external_id) FROM {table} x JOIN project p ON p.id = x.project_id WHERE p.key = %s",
            (project,)).scalar() for kind, table in items.TABLES.items()}
        release = run_sql(conn, "releases", project=project)[0]["release"]
        gaps = [g["requirement"] for g in requirement_gaps(conn, release, project)][:3]
    async with Client(server.build(), extensions=APPS) as client:
        for kind, item in first.items():
            if item:
                got = await client.call_tool("trace_item", {"item": item.lower(), "project": project})
                data = drawn(got)["data"]
                assert not got.is_error and (data["kind"], data["id"]) == (kind, item) and item in words(got)
        for item in gaps:
            data = drawn((await client.call_tool("trace_item", {"item": item, "project": project})))["data"]
            assert not data["verdict_covered"] and not any(t["counts"] for t in data["tests"])


@pytest.mark.anyio
@pytest.mark.parametrize("project, item", [
    ("REFERENCE", "REQ-059"), ("REFERENCE", "TC-0082"), ("REFERENCE", "DEF-0056"), ("REFERENCE", "AC-0183"),
    ("SET_A", "COM-151"), ("SET_B", "KB-002/Regression"), ("SET_C", "MBF-01")])
async def test_a_trail_is_what_the_web_page_shows(project, item, monkeypatch):
    page = {}
    for module in (web_app, requirement):
        monkeypatch.setattr(module, "page", lambda request, name, conn, **context: page.update(context))
    request = SimpleNamespace(state=SimpleNamespace(project=SimpleNamespace(key=project)), query_params={}, cookies={})
    with core.reading() as conn:
        web_app.item_page(request, item, project, conn)
    got = await call("trace_item", item=item, project=project)
    data = drawn(got)["data"]
    assert data["fields"] == core.plain(page["rec"]["fields"])
    if "related" in page:
        assert [r["item"] for r in data["related"]] == [r["item"] for r in page["related"]]
    assert [(r["release"], r["rule"], r["detail"]) for r in data["reasons"]] == \
           [(r["release"], r["rule"], r["detail"]) for r in page["reasons"]]
    if "criteria" in page:            # a requirement
        assert {t["test"] for t in data["tests"]} == {t["id"] for t in page["tests"]}
        assert {t["test"] for t in data["tests"] if t["counts"]} == {t["id"] for t in page["tests"] if t["active"]}
        assert [d["defect"] for d in data["defects"]] == [d["id"] for d in page["defects"]]
    elif "tests" in page:
        assert [t["link"] for t in data["tests"]] == [t["link"] for t in page["tests"]]
    if "upstream" in page:
        assert [{k: v for k, v in u.items() if k != "title"} for u in data["up"]] == core.plain(page["upstream"])
    if "runs" in page:
        assert data["runs"] == core.plain(page["runs"]) and data["defects"] == core.plain(page["defects"])
    assert drawn(got)["link"].endswith(f"/p/{project}/items/{item}")


@pytest.mark.anyio
@pytest.mark.parametrize("arguments, says", [
    ({"item": "REQ-9999"}, "REFERENCE has no record REQ-9999"),
    ({"item": "COM-107"}, "There is one in SET_A"),
    ({"item": "r26.10"}, "R26.10 is a release. Use get_readiness"),
    ({"item": "CR-901", "project": "SET_C"}, "is a change. Use get_change_impact"),
    ({"item": "REQ-001", "project": "SET_X"}, "There is no project SET_X")])
async def test_an_id_that_has_no_trail_says_where_to_look(arguments, says):
    got = await call("trace_item", **arguments)
    assert got.is_error and says in words(got)


@pytest.mark.anyio
async def test_an_unknown_release_has_no_coverage():
    got = await call("get_coverage", release="R99", project="SET_A")
    assert got.is_error and "R24.11" in words(got)


def test_a_long_list_in_the_text_says_how_many_are_left():
    lines = records.listed(list(range(30)), str)
    assert len(lines) == records.LISTED + 1 and re.fullmatch(r"- and 5 more", lines[-1])
