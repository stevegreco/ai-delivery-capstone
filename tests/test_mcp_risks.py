"""W8-18: accepting a risk from Claude. Every write is rolled back, and none is under a real person's name.
No LLM calls."""

import json

import pytest
from mcp.client import Client

from delivery_assurance import risk_acceptance
from delivery_assurance.mcp_server import core, server
from delivery_assurance.readiness import assess
from delivery_assurance.web.guided.next_steps import can_accept
from mcp_kit import APPS, rolled_back, words  # noqa: F401 (a fixture)

WHO, WHY = "Test Fixture", "test fixture"
S2 = {"release": "R27.01", "rule": "OPEN_S2_DEFECT", "item": "DEF-0038"}
S1 = {"release": "R26.10", "rule": "OPEN_S1_DEFECT"}
pytestmark = pytest.mark.anyio


def views() -> Client:
    return Client(server.build(), extensions=APPS)


async def shown(client, **args):
    got = await client.call_tool("show_risk", args)
    assert not got.is_error, words(got)
    return got, got.structured_content["data"], (got.meta or {}).get(core.TICKET)


async def decide(client, ticket, action="accept", reviewer=WHO, reason=WHY):
    return await client.call_tool("decide_risk", {"ticket": ticket, "reviewer": reviewer, "reason": reason,
                                                  "action": action})


def reason_of(conn, release, rule, item, project="REFERENCE"):
    return next(r for r in assess(conn, release, project).reasons if (r["rule"], r["item"]) == (rule, item))


def rows(conn, release="R27.01", project="REFERENCE") -> int:
    return len(risk_acceptance.history(conn, release, project))


async def test_the_list_is_what_the_rules_let_a_person_accept(rolled_back):  # noqa: F811
    async with views() as client:
        for project, release in (("REFERENCE", "R26.11"), ("SET_A", "R24.11"), ("SET_B", "RC-2026.10"),
                                 ("SET_C", "Train-7"), ("DEMO", "D27.01")):
            got, data, ticket = await shown(client, release=release.lower(), project=project.lower())
            result = assess(rolled_back, release, project)
            assert ({(r["rule"], r["item"]) for r in data["acceptable"]}
                    == {(r["rule"], r["item"]) for r in result.reasons if can_accept(r)})
            assert data["decision"] == result.decision and ticket is None
            assert all(r["item"] in words(got) for r in data["acceptable"])


async def test_one_risk_has_its_record_evidence_and_what_else_blocks(rolled_back):  # noqa: F811
    async with views() as client:
        got, data, ticket = await shown(client, **{**S2, "item": "def-0038"})
    result = assess(rolled_back, "R27.01")
    assert data["can_accept"] and data["acceptance"] is None and data["record"]["fields"]["severity"] == "S2"
    assert [e["id"] for e in data["evidence"]] == reason_of(rolled_back, **S2)["evidence"]
    assert len(data["others"]) == sum(r["impact"] == "BLOCKED" for r in result.reasons) - 1
    assert "Accepted: no. A person may accept it." in words(got)
    assert ticket and ticket not in words(got) and ticket not in json.dumps(got.structured_content)


async def test_accept_then_withdraw(rolled_back):  # noqa: F811
    async with views() as client:
        _, _, ticket = await shown(client, **S2)
        done = await decide(client, ticket, reviewer=" Test  Fixture ")
        assert not done.is_error, words(done)
        reason = reason_of(rolled_back, **S2)
        assert reason["impact"] == "ACCEPTED_RISK" and reason["acceptance"]["accepted_by"] == WHO
        blocked = sum(r["impact"] == "BLOCKED" for r in assess(rolled_back, "R27.01").reasons)
        assert reason["acceptance"]["id"] in words(done) and WHO in words(done)
        assert f"R27.01 is now BLOCKED: {blocked} reasons still block it." in words(done)
        assert core.TICKET not in (done.meta or {})
        assert (await decide(client, ticket)).is_error and rows(rolled_back) == 1       # one click, one record

        got, data, ticket = await shown(client, **S2)
        assert data["acceptance"]["id"] == reason["acceptance"]["id"] and f"by {WHO}" in words(got)
        refused = await decide(client, ticket)
        assert refused.is_error and "already accepted" in words(refused)
        done = await decide(client, ticket, "withdraw")
        assert not done.is_error and "withdrew" in words(done)
        assert reason_of(rolled_back, **S2)["impact"] == "BLOCKED"
        _, data, _ = await shown(client, release="R27.01")
        assert [h["action"] for h in data["history"]] == ["REVOKE", "ACCEPT"] and data["accepted"] == []


async def test_nobody_can_accept_a_critical_defect(rolled_back):  # noqa: F811
    item = next(r["item"] for r in assess(rolled_back, "R26.10").reasons if r["rule"] == S1["rule"])
    async with views() as client:
        got, data, ticket = await shown(client, **S1, item=item)
        assert ticket is None and not data["can_accept"] and "critical defect" in words(got)
        # Even with a ticket that should never exist, the core refuses.
        forged = {**S1, "item": item, "project": "REFERENCE", "accepted": False, "last": None}
        core._tickets["forged"] = ("decide_risk", json.dumps(forged))
        try:
            refused = await decide(client, "forged")
        finally:
            core._tickets.pop("forged", None)
        assert refused.is_error and "can't be accepted" in words(refused) and rows(rolled_back, "R26.10") == 0


async def test_a_decision_made_elsewhere_after_the_view_was_opened(rolled_back):  # noqa: F811
    def elsewhere(action="ACCEPT"):     # the function the web app and the command line call
        risk_acceptance.record(rolled_back, **S2, accepted_by="Someone Else", reason=WHY, action=action)

    async with views() as client:
        _, _, ticket = await shown(client, **S2)
        elsewhere()
        refused = await decide(client, ticket)
        assert refused.is_error and "Someone else decided" in words(refused) and rows(rolled_back) == 1
        # Withdrawn and accepted again: still accepted, but not the acceptance that was on screen.
        _, data, ticket = await shown(client, **S2)
        assert data["acceptance"]["accepted_by"] == "Someone Else"
        elsewhere("REVOKE")
        elsewhere()
        refused = await decide(client, ticket, "withdraw")
        assert refused.is_error and rows(rolled_back) == 3


async def test_a_missing_reason_name_or_action_can_be_corrected(rolled_back):  # noqa: F811
    async with views() as client:
        _, _, ticket = await shown(client, **S2)
        for wrong in ({"reason": "  "}, {"reviewer": " "}, {"action": "withdraw"}, {"action": "approve"}):
            assert (await decide(client, ticket, **wrong)).is_error and rows(rolled_back) == 0
        assert not (await decide(client, ticket)).is_error and rows(rolled_back) == 1


async def test_another_project_keeps_its_own_acceptances(rolled_back):  # noqa: F811
    risk = {"release": "RC-2026.10", "rule": "OPEN_S2_DEFECT", "item": "KBUG-001"}
    async with views() as client:
        _, _, ticket = await shown(client, **risk, project="SET_B")
        done = await decide(client, ticket)
        assert not done.is_error and "SET_B" in words(done)
    assert reason_of(rolled_back, **risk, project="SET_B")["impact"] == "ACCEPTED_RISK"
    assert rows(rolled_back, "RC-2026.10", "SET_B") == 1 and rows(rolled_back, "RC-2026.10") == 0


async def test_an_acceptance_whose_reason_is_gone_can_still_be_withdrawn(rolled_back):  # noqa: F811
    risk_acceptance.record(rolled_back, **S2, accepted_by=WHO, reason=WHY)
    rolled_back.exec_driver_sql("UPDATE defect SET status = 'CLOSED' WHERE external_id = 'DEF-0038' AND project_id = "
                                "(SELECT id FROM project WHERE key = 'REFERENCE')")
    async with views() as client:
        _, data, _ = await shown(client, release="R27.01")
        assert [a["applies"] for a in data["accepted"]] == [False]
        got, data, ticket = await shown(client, **S2)
        assert data["reason"] is None and "no longer give this reason" in words(got)
        done = await decide(client, ticket, "withdraw")
        assert not done.is_error and "withdrew" in words(done) and rows(rolled_back) == 2
        _, data, ticket = await shown(client, **S2)
        assert ticket is None and "nothing to accept" in data["why_not"]


async def test_a_client_without_views_reads_but_cannot_decide(rolled_back):  # noqa: F811
    async with views() as client:
        _, _, ticket = await shown(client, **S2)
    async with Client(server.build()) as client:
        got, _, none = await shown(client, **S2)
        assert none is None and "Only a person" in words(got) and "/guided/p/REFERENCE/R27.01/risk/" in words(got)
        refused = await decide(client, ticket)
        assert refused.is_error and rows(rolled_back) == 0


async def test_a_question_it_cannot_answer_says_what_to_do(rolled_back):  # noqa: F811
    async with views() as client:
        for args, says in (({"rule": "OPEN_S2_DEFECT"}, "both the rule and the item"), ({"item": "DEF-0038"}, "both"),
                           ({"rule": "OPEN_S2_DEFECT", "item": "DEF-9999"}, "no OPEN_S2_DEFECT reason")):
            got = await client.call_tool("show_risk", {"release": "R27.01", **args})
            assert got.is_error and says in words(got)
