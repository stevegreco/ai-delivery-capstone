"""W8-18: the review queue, one draft, and a person's decision on it, through a real client in memory.
Nothing is kept: every test runs in one transaction that is rolled back. No LLM calls."""

import pytest
from fastapi.testclient import TestClient
from mcp.client import Client
from sqlalchemy import text

from delivery_assurance.mcp_server import core, server
from delivery_assurance.review_queue import decisions, parse_item
from delivery_assurance.web.app import app
from delivery_assurance.web.core import db, writer
from delivery_assurance.web.reviews import load_draft, waiting
from mcp_kit import APPS, drawn, rolled_back, words  # noqa: F401  (rolled_back is a fixture)
from test_review_tests import generated as sample_test
from test_web_reviews import candidate, generated

pytestmark = pytest.mark.anyio
WHO = "Ana Ruiz"


@pytest.fixture
def conn(rolled_back):  # noqa: F811
    return rolled_back


@pytest.fixture
def site(conn):
    """The web app, on the same connection as the MCP server."""
    app.dependency_overrides[db] = lambda: conn
    app.dependency_overrides[writer] = lambda: core.writing
    yield TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"}, follow_redirects=False)
    app.dependency_overrides.clear()


def claude() -> Client:
    return Client(server.build(), extensions=APPS)


async def opened(client, ref) -> str:
    """Open a draft, and return the ticket its view was given."""
    shown = await client.call_tool("show_draft", {"ref": str(ref)})
    assert not shown.is_error, words(shown)
    return shown.meta[core.TICKET]


async def decide(client, ticket, action="approve", reviewer=WHO, **more):
    return await client.call_tool("decide_draft", {"ticket": ticket, "action": action, "reviewer": reviewer, **more})


async def edit(client, ticket, **more):
    return await client.call_tool("edit_draft", {"ticket": ticket, "reviewer": WHO, **more})


def actions(conn, ref) -> list[str]:
    return [d["action"] for d in decisions(conn, parse_item(str(ref)))]


# --- Reading ------------------------------------------------------------------------------

async def test_the_queue_is_the_web_apps_in_the_same_order(conn):
    test, ac = f"T{generated(conn, expected_result='returns <code>')}", str(candidate(conn))
    async with claude() as client:
        got = await client.call_tool("show_review_queue", {})
        tests = await client.call_tool("show_review_queue", {"kind": "test", "ac": "ac-0092"})
    jobs = {j["kind"]: j["drafts"] for j in drawn(got)["data"]["jobs"]}
    for kind in ("ac", "test"):
        assert [(d["ref"], d["verdict"], d["why"]) for d in jobs[kind]] == \
            [(d.ref, d.verdict, d.why) for d in waiting(conn) if d.kind == kind and d.asked]
    assert ac in [d["ref"] for d in jobs["ac"]]
    [job] = drawn(tests)["data"]["jobs"]
    assert [d["ref"] for d in job["drafts"]] == [test] and job["drafts"][0]["verdict"] == "fix"
    assert test in words(tests) and "needs a fix: The expected result has a placeholder" in words(tests)
    assert core.TICKET not in (got.meta or {})


async def test_drafts_nobody_asked_for_are_only_counted(conn):
    asked, sample = f"T{generated(conn)}", f"T{sample_test(conn, requirement='REQ-059', source_ac='AC-0185')}"
    async with claude() as client:
        got = await client.call_tool("show_review_queue", {})
        named = await client.call_tool("show_review_queue", {"ac": "AC-0185"})
        await opened(client, sample)                # it can still be opened by its ref
    listed = [d["ref"] for j in drawn(got)["data"]["jobs"] for d in j["drafts"]]
    assert asked in listed and sample not in listed
    assert "under Other drafts" in words(got) and "/review?other=1" in words(got)
    assert sample in words(named) and "under Other drafts" not in words(named)


async def test_an_empty_queue_says_what_to_do_next_and_a_wrong_kind_is_refused(conn):
    generated(conn)         # another draft that waits: a new database, like CI's, has none
    async with claude() as client:
        one = await client.call_tool("show_review_queue", {"ac": "AC-9999"})
        assert "from AC-9999" in words(one) and "without a filter" in words(one)
        assert (await client.call_tool("show_review_queue", {"kind": "stories"})).is_error
        conn.execute(text("UPDATE ac_candidate SET status = 'REJECTED' WHERE status = 'DRAFT'"))
        conn.execute(text("UPDATE test_candidate SET status = 'REJECTED' WHERE status = 'DRAFT'"))
        none = await client.call_tool("show_review_queue", {})
        assert drawn(none)["data"]["total"] == 0 and "get_readiness" in words(none)


async def test_a_draft_shows_what_it_rests_on_and_says_a_person_decides(conn):
    ref = f"T{generated(conn, check='FLAGGED', questions=['Which status code?'])}"
    async with claude() as client:
        got = await client.call_tool("show_draft", {"ref": ref.lower()})
    data, said = drawn(got)["data"], words(got)
    for part in ("Replay creates no second charge", "Submit it again", "[DOC-06-T1]", "Which status code?", "AC-0092",
                 "needs a note", "Only a person can approve"):
        assert part in said
    assert [s["id"] for s in data["sources"]] == ["AC-0092", "DOC-06-T1", "API-003"] and data["sources"][0]["text"]
    assert data["look_at"] == load_draft(conn, ref).look_at(None)
    ticket = got.meta[core.TICKET]
    assert ticket not in said and ticket not in str(drawn(got))


async def test_unknown_drafts_and_other_projects_are_refused(conn):
    other = candidate(conn)
    conn.execute(text("UPDATE ac_candidate SET project = 'SET_A' WHERE id = :i"), {"i": other})
    async with claude() as client:
        for ref, why in (("nope", "Use 72"), ("T999999", "not found"), (str(other), "belongs to SET_A")):
            got = await client.call_tool("show_draft", {"ref": ref})
            assert got.is_error and why in words(got) and "uv run" not in words(got)


# --- Deciding -----------------------------------------------------------------------------

async def test_an_approval_in_claude_shows_in_the_web_app(conn, site):
    test, ac = f"T{generated(conn)}", str(candidate(conn))
    async with claude() as client:
        for ref, prefix in ((test, "TC-G"), (ac, "AC-0044-G")):
            ticket = await opened(client, ref)
            done = await decide(client, ticket, reviewer=" Ana  Ruiz ")
            [made] = decisions(conn, parse_item(ref))
            assert (made["action"], made["reviewer"]) == ("APPROVE", WHO)
            assert made["external_id"].startswith(prefix)
            assert words(done).startswith(f"Approved {ref}, by {WHO}. It is now {made['external_id']}.")
            data = drawn(done)["data"]
            assert not data["open"] and data["next"] != ref and core.TICKET not in (done.meta or {})
            assert (await decide(client, ticket)).is_error          # a second click
            assert load_draft(conn, ref).state.status == "APPROVED"
            assert ref not in [d.ref for d in waiting(conn)]
            assert "that is final" in site.get(f"/review/{ref}").text
            assert site.get(f"/p/REFERENCE/items/{made['external_id']}").status_code == 200


async def test_a_decision_in_the_web_app_first_stops_the_click_in_claude(conn, site):
    ref = f"T{generated(conn)}"
    async with claude() as client:
        ticket = await opened(client, ref)
        assert site.post(f"/review/{ref}/decide", data={"seen": 0, "reviewer": "Bo", "action": "approve"}).status_code == 303
        late = await decide(client, ticket, "reject", note="duplicate")
        assert late.is_error and "after you opened it" in words(late)
        assert (await edit(client, ticket, title="Another")).is_error
    assert actions(conn, ref) == ["APPROVE"]


@pytest.mark.parametrize("made, why", [
    (dict(expected_result="returns <code>"), "placeholder in the expected result"),
    (dict(check="BLOCKED", problems=[{"problem": "NO_CITATION", "detail": "x"}]), "NO_CITATION")])
async def test_a_blocked_draft_cannot_be_approved(conn, made, why):
    ref = f"T{generated(conn, **made)}"
    async with claude() as client:
        ticket = await opened(client, ref)
        refused = await decide(client, ticket, note="looks fine")
        assert refused.is_error and why in words(refused) and not actions(conn, ref)
        assert not (await decide(client, ticket, "reject", note="can't be tested")).is_error
    assert load_draft(conn, ref).state.status == "REJECTED"


async def test_a_missing_note_or_name_can_be_added_and_sent_with_the_same_ticket(conn):
    ref = f"T{generated(conn, check='FLAGGED')}"
    async with claude() as client:
        ticket = await opened(client, ref)
        for args, why in ((dict(), "needs a note"), (dict(note="ok", reviewer=" "), "Enter your name"),
                          (dict(action="reject"), "needs a reason"), (dict(action="skip", note="x"), "Choose approve")):
            refused = await decide(client, ticket, **args)
            assert refused.is_error and why in words(refused) and "--note" not in words(refused)
        assert not actions(conn, ref)
        assert not (await decide(client, ticket, note="read DOC-06 row 1")).is_error
    assert decisions(conn, parse_item(ref))[0]["note"] == "read DOC-06 row 1"


async def test_an_edit_needs_its_own_decision_with_a_new_ticket(conn):
    ref = f"T{generated(conn)}"
    async with claude() as client:
        first = await opened(client, ref)
        assert "changes nothing" in words(await edit(client, first, title="Replay creates no second charge ", steps=""))
        saved = await edit(client, first, title="Replay is safe", steps="Submit it\nSubmit it again")
        data, second = drawn(saved)["data"], saved.meta[core.TICKET]
        assert data["open"] and data["edited"] and data["current"]["steps"] == ["Submit it", "Submit it again"]
        assert data["current"]["expected_result"] == "the existing payment is returned"      # left out: unchanged
        assert "still needs a decision" in words(saved) and second != first
        assert (await decide(client, first, note="old ticket")).is_error
        assert "needs a note" in words(await decide(client, second))
        assert not (await decide(client, second, note="clearer steps")).is_error
    assert actions(conn, ref) == ["APPROVE", "EDIT"]


async def test_an_edited_criterion_is_checked_again(conn):
    ref = str(candidate(conn))
    async with claude() as client:
        saved = await edit(client, await opened(client, ref), then="p95 checkout latency is at most 300 ms")
        assert drawn(saved)["data"]["verdict"] == "fix" and "can't be approved until" in words(saved)
        assert (await decide(client, saved.meta[core.TICKET], note="tighter")).is_error


async def test_a_ticket_decides_only_the_draft_it_was_shown_with(conn):
    mine, other = f"T{generated(conn)}", f"T{generated(conn, requirement='REQ-059', source_ac='AC-0185')}"
    async with claude() as client:
        ticket = await opened(client, mine)
        await decide(client, ticket, ref=other)         # whatever else the call says
    assert not actions(conn, other)
    assert load_draft(conn, other).state.status == "DRAFT"


async def test_a_client_without_views_cannot_decide(conn):
    ref = f"T{generated(conn)}"
    async with claude() as client:
        stolen = await opened(client, ref)
    async with Client(server.build()) as client:
        shown = await client.call_tool("show_draft", {"ref": ref})
        assert core.TICKET not in (shown.meta or {}) and "In the web app: " in words(shown)
        for refused in (await decide(client, stolen), await edit(client, stolen, title="Mine"), await decide(client, "")):
            assert refused.is_error and "Only a person" in words(refused)
    assert not actions(conn, ref)


async def test_nothing_the_model_can_call_here_changes_a_decision(conn):
    ref = f"T{generated(conn)}"
    before = [dict(d) for d in decisions(conn)]
    async with claude() as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        visible = {n for n, t in tools.items() if ((t.meta or {}).get("ui") or {}).get("visibility") != ["app"]}
        assert not visible & {"decide_draft", "edit_draft"}
        for name in ("show_review_queue", "show_draft"):
            assert name in visible and tools[name].annotations.read_only_hint
            await client.call_tool(name, {"ref": ref, "kind": "all", "action": "approve", "reviewer": WHO, "note": "ok",
                                          "title": "Mine"})
        for guess in ("", ref, "made-up"):
            assert (await decide(client, guess, note="ok")).is_error
            assert (await edit(client, guess, title="Mine")).is_error
    assert [dict(d) for d in decisions(conn)] == before and load_draft(conn, ref).state.status == "DRAFT"
