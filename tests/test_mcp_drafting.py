"""W8-18: drafts written by the user's own assistant. Sent through a real client, in one transaction
that is rolled back. No LLM calls: the model is made to fail if anything asks it."""

import json
import re
from contextlib import contextmanager
from functools import partial

import pytest
from fastapi.testclient import TestClient
from mcp.client import Client
from sqlalchemy import insert, select, text

from delivery_assurance import ac_generation, grounding, llm, test_generation
from delivery_assurance.drafting_runs import LOCK, DraftingRun, latest_run
from delivery_assurance.llm.usage import LlmCall
from delivery_assurance.mcp_server import core, server
from delivery_assurance.review import ReviewError, approve
from delivery_assurance.review_tests import approve_test, edit_test, load_test
from delivery_assurance.web.app import app
from delivery_assurance.web.core import db, writer
from delivery_assurance.web.reviews import load_draft, waiting
from mcp_kit import APPS, drawn, rolled_back, words  # noqa: F401  (a fixture)

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("no_model")]
APPROVED, UNCLEAR = "AC-0092", "AC-0044"
UNAPPROVED = "AC-0065"


@pytest.fixture
def no_model(monkeypatch):
    def paid(*args, **kwargs):
        raise AssertionError("a model was called")
    for module in (llm, ac_generation, test_generation, grounding):
        monkeypatch.setattr(module, "complete", paid)


def a_test(**changes) -> dict:
    return {"title": "A replay makes no second transaction", "test_type": "NEGATIVE",
            "preconditions": "an authorized payment exists", "steps": ["Submit the same request twice"],
            "expected_result": "no duplicate business transaction is created", "endpoint": None,
            "expected_status": None, "values": [], "cites": [1], **changes}


def criterion(**changes) -> dict:
    return {"given": "a signed-in customer", "when": "the page is requested",
            "then": "it answers within <latency target>", "cites": [1], **changes}


async def brief_for(client, ac=APPROVED, **more) -> str:
    got = await client.call_tool("get_drafting_brief", {"ac": ac, **more})
    assert not got.is_error, words(got)
    return re.match(r"Brief (\w{16}):", words(got))[1]


async def submit(client, drafts, ac=APPROVED, kind="test", brief=None, **more):
    brief = brief or await brief_for(client, ac, kind=kind)
    return await client.call_tool("submit_drafts", {"ac": ac, "kind": kind, "brief": brief, "drafts": drafts, **more})


def drafts_in(result) -> list[dict]:
    assert not result.is_error, words(result)
    return drawn(result)["data"]["drafts"]


async def test_the_brief_has_our_rules_the_evidence_as_data_and_the_shape():
    async with Client(server.build(), extensions=APPS) as client:
        got = words(await client.call_tool("get_drafting_brief", {"ac": " ac-0092 ", "focus": "duplicate payments"}))
        code = re.match(r"Brief (\w+):", got)[1]
        rules, data, how = re.split(rf"<<<{code}\n|\n{code}>>>", got)
        assert test_generation.INSTRUCTIONS in rules and "Request:\nduplicate payments" in data
        assert "[1] AC-0092" in data and "API-003" in data and '"expected_result"' in how
        assert code == await brief_for(client, focus="duplicate  payments")      # nothing changed, same code
        assert code != await brief_for(client)


async def test_the_model_is_told_the_shape_of_both_kinds():
    async with Client(server.build(), extensions=APPS) as client:
        tool = next(t for t in (await client.list_tools()).tools if t.name == "submit_drafts")
    tests, criteria = tool.input_schema["properties"]["drafts"]["anyOf"]
    assert "expected_result" in tests["items"]["required"] and tests["maxItems"] == 5
    assert criteria["items"]["required"] == ["given", "when", "then", "cites"]
    assert "$ref" not in json.dumps(tool.input_schema) and tool.annotations.read_only_hint is False


async def test_a_good_draft_waits_for_a_person_and_needs_a_note(rolled_back):  # noqa: F811
    async with Client(server.build(), extensions=APPS) as client:
        got = await submit(client, [a_test()])
    [d] = drafts_in(got)
    assert (d["check"], d["stands"], d["problems"]) == ("FLAGGED", "ready", [])
    assert "None is approved" in words(got) and "no AI fact-check ran" in words(got)
    assert d["ref"] in [w.ref for w in waiting(rolled_back)]
    state = load_test(rolled_back, int(d["ref"][1:]))
    assert state.verdict is None and state.status == "DRAFT"
    with pytest.raises(ReviewError, match="needs a note"):
        approve_test(rolled_back, state.id, "Dana Lee")
    _, external_id = approve_test(rolled_back, state.id, "Dana Lee", "Compared with DOC-02")
    model = rolled_back.execute(text("SELECT model FROM test_case WHERE external_id = :e"),
                                {"e": external_id}).scalar_one()
    assert model.endswith("(reported)")


@pytest.mark.parametrize("changes, says", [
    (dict(expected_result="it answers within 7 seconds"), "7 is not in the cited text"),
    (dict(endpoint="API-999"), "API-999 is not an endpoint the test cites"),
    (dict(steps=["POST /api/v2/payments/undo"]), "/api/v2/payments/undo is not the path"),
    (dict(cites=[1, 99]), "[99] is not in the pack"),
])
async def test_a_draft_that_breaks_a_rule_is_blocked_and_the_rest_is_kept(rolled_back, changes, says):  # noqa: F811
    async with Client(server.build(), extensions=APPS) as client:
        got = await submit(client, [a_test(), a_test(**changes)])
    good, bad = drafts_in(got)
    assert good["check"] == "FLAGGED" and bad["check"] == "BLOCKED"
    assert says in words(got) and says in " ".join(bad["problems"])
    with pytest.raises(ReviewError, match="can't be approved"):
        approve_test(rolled_back, int(bad["ref"][1:]), "Dana Lee", "I want it anyway")


async def test_a_placeholder_for_the_expected_result_is_not_called_ready(rolled_back):  # noqa: F811
    async with Client(server.build(), extensions=APPS) as client:
        got = await submit(client, [a_test(expected_result="returns <code>")], open_questions=["Which code?"])
    assert drafts_in(got)[0]["stands"] == "fix"
    assert "expected result has a placeholder" in words(got) and "Which code?" in words(got)


async def test_a_brief_works_once_and_only_for_what_it_was_made_for(rolled_back):  # noqa: F811
    async with Client(server.build(), extensions=APPS) as client:
        brief = await brief_for(client)
        for other in (dict(brief="0" * 16), dict(brief=brief, focus="something else"),
                      dict(brief=brief, ac="AC-0091"), dict(brief=brief, kind="ac", drafts=[criterion()])):
            refused = await submit(client, **{"drafts": [a_test()], **other})
            assert refused.is_error and "out of date" in words(refused)
        before = latest_run(rolled_back, "test", APPROVED)
        first = drafts_in(await submit(client, [a_test()], brief=brief))
        after = latest_run(rolled_back, "test", APPROVED)
        again = await submit(client, [a_test()], brief=brief)
        assert again.is_error and "already saved" in words(again)
        assert latest_run(rolled_back, "test", APPROVED) == after > before
        told = words(await client.call_tool("get_drafting_brief", {"ac": APPROVED}))
        assert f"Still undecided for {APPROVED}: {first[0]['ref']}" in told


async def test_drafts_a_person_has_edited_are_not_replaced(rolled_back):  # noqa: F811
    async with Client(server.build(), extensions=APPS) as client:
        ref = drafts_in(await submit(client, [a_test()]))[0]["ref"]
        brief = await brief_for(client)
        edit_test(rolled_back, int(ref[1:]), "Test Fixture", title="A clearer title")
        before = latest_run(rolled_back, "test", APPROVED)
        for refused in (await client.call_tool("get_drafting_brief", {"ac": APPROVED}),
                        await submit(client, [a_test()], brief=brief)):
            assert refused.is_error and f"A person has edited {ref}" in words(refused)
        assert latest_run(rolled_back, "test", APPROVED) == before


async def test_a_wrong_shape_is_refused_by_field_and_can_be_sent_again(rolled_back):  # noqa: F811
    async with Client(server.build(), extensions=APPS) as client:
        brief = await brief_for(client)
        incomplete = {k: v for k, v in a_test().items() if k != "steps"}
        calls = rolled_back.execute(text("SELECT count(*) FROM llm_call")).scalar_one()
        refused = await submit(client, [a_test(), incomplete], brief=brief)
        assert refused.is_error and "draft 2, steps: Field required" in words(refused)
        assert "drafts: List should have at least 1 item" in words(await submit(client, [], brief=brief))
        assert rolled_back.execute(text("SELECT count(*) FROM llm_call")).scalar_one() == calls
        drafts_in(await submit(client, [a_test()], brief=brief))


async def test_what_cannot_be_drafted_from_is_refused():
    async with Client(server.build(), extensions=APPS) as client:
        for args, says in [({"ac": UNAPPROVED}, "APPROVED ACs only"),
                           ({"ac": "AC-9999"}, "unknown acceptance criterion"),
                           ({"ac": APPROVED, "project": "SET_A"}, "REFERENCE project only")]:
            for tool, more in (("get_drafting_brief", {}),
                               ("submit_drafts", {"kind": "test", "brief": "x", "drafts": [a_test()]})):
                refused = await client.call_tool(tool, args | more)
                assert refused.is_error and says in words(refused)


async def test_a_paid_run_for_the_same_criterion_goes_first(rolled_back):  # noqa: F811
    async with Client(server.build(), extensions=APPS) as client:
        brief = await brief_for(client)
        run = rolled_back.execute(insert(DraftingRun).values(
            project="REFERENCE", kind="test", source_ac=APPROVED, started_by="app")
            .returning(DraftingRun.id)).scalar_one()
        with core.web.engine().connect() as other:      # a run is alive while another connection holds its lock
            other.execute(text("SELECT pg_advisory_lock(:l, :i)"), {"l": LOCK, "i": run})
            try:
                refused = await submit(client, [a_test()], brief=brief)
                assert refused.is_error and "right now" in words(refused)
                assert (await client.call_tool("get_drafting_brief", {"ac": APPROVED})).is_error
            finally:
                other.execute(text("SELECT pg_advisory_unlock(:l, :i)"), {"l": LOCK, "i": run})


async def test_criteria_get_the_same_checks_and_the_same_gate(rolled_back):  # noqa: F811
    async with Client(server.build(), extensions=APPS) as client:
        got = await submit(client, [criterion(), criterion(then="it answers within 7 seconds"), criterion(cites=[])],
                           ac=UNCLEAR, kind="ac")
    good, number, uncited = drafts_in(got)
    assert [d["check"] for d in (good, number, uncited)] == ["FLAGGED", "BLOCKED", "BLOCKED"]
    assert "clarity rating" in words(got) and uncited["stands"] == "reject"
    assert good["ref"] in [w.ref for w in waiting(rolled_back)]
    with pytest.raises(ReviewError, match="needs a note"):
        approve(rolled_back, int(good["ref"]), "Dana Lee")
    assert approve(rolled_back, int(good["ref"]), "Dana Lee", "Owner will set the target")[1].startswith(UNCLEAR)


async def test_the_web_app_shows_the_drafts_and_no_false_cost(rolled_back):  # noqa: F811
    async with Client(server.build(), extensions=APPS) as client:
        test = drafts_in(got := await submit(client, [a_test()]))[0]["ref"]
        ac = drafts_in(await submit(client, [criterion()], ac=UNCLEAR, kind="ac"))[0]["ref"]
    calls = rolled_back.execute(select(LlmCall).where(LlmCall.provider == "mcp-client")).mappings().all()
    assert calls and all(c["cost_usd"] is None and c["input_tokens"] == c["output_tokens"] == 0 for c in calls)

    @contextmanager
    def savepoint(conn):
        with conn.begin_nested():
            yield conn
    app.dependency_overrides[db] = lambda: rolled_back
    app.dependency_overrides[writer] = lambda: partial(savepoint, rolled_back)
    try:
        web = TestClient(app, base_url="http://localhost")
        pages = {p: web.get(p) for p in (f"/review/{test}", f"/review/{ac}", "/runs", "/quality")}
        queue = web.get(drawn(got)["link"].removeprefix("http://localhost:8000"))
    finally:
        app.dependency_overrides.clear()
    assert all(p.status_code == 200 for p in [*pages.values(), queue])
    assert "No fact-check" in pages[f"/review/{test}"].text and "Clarity not rated" in pages[f"/review/{ac}"].text
    assert "own assistant wrote these drafts" in queue.text and "The run cost" not in queue.text
    assert "(reported)" in pages["/runs"].text and "assistant-drafting" in pages["/quality"].text
    assert load_draft(rolled_back, test).verdict == "ready"


@pytest.mark.parametrize("ac,kind,draft", [(APPROVED, "test", a_test()), (UNCLEAR, "ac", criterion())])
async def test_the_draft_view_says_that_no_fact_check_ran(rolled_back, ac, kind, draft):
    async with Client(server.build(), extensions=APPS) as client:
        ref = drafts_in(await submit(client, [draft], ac, kind))[0]["ref"]
        got = await client.call_tool("show_draft", {"ref": ref})
    data, said = drawn(got)["data"], words(got)
    assert data["by_assistant"] and data["look_at"][0].startswith("no AI fact-check ran")
    assert "AI fact-check: none ran" in said
    for wrong in ("no answer", "didn't rate"):
        assert wrong not in said and not any(wrong in x for x in data["look_at"])
