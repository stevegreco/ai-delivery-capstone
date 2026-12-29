"""W8-17: the test agent in the Guided view, under the same ADR 0013 rules as on its Records page.
A scripted model stands in for the paid calls; test_agent_runs' fixture deletes the runs."""

import re

import pytest

from delivery_assurance import agent
from delivery_assurance.mock_runner import AgentApproval, AgentExecution
from delivery_assurance.web import agent_pages
from test_agent_runs import DONE, PROPOSE, SUMMARY, TRACE, clean, count, new_recorded_run, read  # noqa: F401
from test_web_agent import client, hidden, model  # noqa: F401  (fixtures)
from test_web_guided import AT, plain

# ruff: noqa: F811
AGENT = f"{AT}/agent"


def start(client, model, *before) -> int:
    model(*before, PROPOSE)
    page = client.get(f"{AGENT}?requirement=REQ-042").text
    done = client.post(AGENT, data={"requirement": "REQ-042", "environment": "QA", "seen": hidden(page, "seen")})
    assert done.status_code == 303 and done.headers["location"].startswith(f"{AGENT}/")
    return int(done.headers["location"].rpartition("/")[2])


def decide(client, run_id, action="approve", version="1", reviewer="Dana Lee", **more):
    return client.post(f"{AGENT}/{run_id}/decide",
                       data={"action": action, "version": version, "reviewer": reviewer, **more})


def test_the_start_page_is_free_and_says_what_can_start(client, model):
    fake = model()
    assert "Start the agent, " in client.get(f"{AGENT}?requirement=req-042").text
    page = client.get(f"{AGENT}?requirement=REQ-065").text
    assert "It can’t start." in page and "Start the agent, " not in page and fake.calls == 0


def test_a_run_waits_is_approved_once_and_is_explained(client, model):
    run_id = start(client, model, TRACE)
    page = client.get(f"{AGENT}/{run_id}").text
    assert "May the agent run this test?" in page and "TC-0058" in page and "Decide by" in page
    assert "wants to run a test and waits for your answer" in client.get(AT).text
    assert "The test agent waits for you" in client.get(AGENT).text
    assert f'href="{AGENT}/{run_id}">Guided</a>' in client.get(f"/agent/{run_id}").text
    fake = model("RESULT", DONE)
    assert decide(client, run_id, note="go").headers["location"] == f"{AGENT}/{run_id}"
    page = plain(client.get(f"{AGENT}/{run_id}").text)
    assert "The test failed" in page and SUMMARY in page and "Dana Lee approved it on" in page
    assert "R26.10 stands where it stood" in page
    again = decide(client, run_id)
    assert again.status_code == 409 and "already done" in again.text and fake.calls == 2
    assert count(AgentApproval, read(run_id)) == count(AgentExecution, read(run_id)) == 1


def test_a_rejection_costs_nothing(client, model):
    run_id = start(client, model)
    fake = model()
    decide(client, run_id, "reject", note="wrong build")
    page = plain(client.get(f"{AGENT}/{run_id}").text)
    assert "Rejected" in page and "wrong build" in page and fake.calls == 0
    assert count(AgentExecution, read(run_id)) == 0


def test_changed_warnings_need_a_second_look(client, model):
    run_id = start(client, model)
    fake = model()
    with new_recorded_run("build-9999", "2099-01-01"):
        decide(client, run_id)
        page = client.get(f"{AGENT}/{run_id}").text
        assert "look again" in page and hidden(page, "version") == "2" and fake.calls == 0


@pytest.mark.parametrize("bad, why", [(dict(reviewer=" "), "Enter your name"), (dict(action=""), "Choose approve")])
def test_a_refusal_keeps_the_note(client, model, bad, why):
    run_id = start(client, model)
    refused = decide(client, run_id, **{"note": "my own words"} | bad)
    assert refused.status_code == 409 and why in refused.text and "my own words" in refused.text


def test_another_site_or_project_cannot_use_it(client, model):
    run_id = start(client, model)
    assert client.post(f"{AGENT}/{run_id}/decide", data={"action": "approve"},
                       headers={"origin": "http://evil.test"}).status_code == 403
    assert client.get(f"/guided/p/SET_A/R24.11/agent/{run_id}").status_code == 404
    assert client.get(f"{AGENT}/999999").status_code == 404


def test_every_state_draws_a_heading(client, monkeypatch, model):
    from dataclasses import replace
    run_id = start(client, model)
    run = read(run_id)
    for state in agent_pages.STATES:
        monkeypatch.setattr(agent_pages.agent_runs, "get_run", lambda *a, s=state, **k: replace(run, state=s))
        page = client.get(f"{AGENT}/{run_id}")
        assert page.status_code == 200, state
        assert re.search(r"<h1>[A-Z]", page.text), state
        assert ("refresh" in page.headers) == (state == agent.RUNNING)
