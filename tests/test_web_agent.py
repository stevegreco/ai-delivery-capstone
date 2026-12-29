"""W8-15: the test agent pages, with a scripted model in place of the paid calls.

The runs commit, as in test_agent_runs.py, whose fixture deletes them."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, text

from delivery_assurance import agent, agent_runs
from delivery_assurance.agent_runs import APPROVED, EXPIRED, WAITING
from delivery_assurance.db import get_engine
from delivery_assurance.mock_runner import AgentApproval, AgentExecution, AgentRun
from delivery_assurance.web import agent_pages
from delivery_assurance.web.app import app
from test_agent_runs import (DONE, PROPOSE, SUMMARY, TRACE, YES, Model, clean, count, data_change,  # noqa: F401
                             new_recorded_run, read, turn)


@pytest.fixture
def client():
    return TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"},
                      follow_redirects=False)


@pytest.fixture
def model(monkeypatch):
    """Set the turns the next calls play. Any call it wasn't given fails the test."""
    def play(*turns):
        fake = Model(*turns)
        monkeypatch.setattr(agent, "converse", lambda *args, **options: fake(*args))
        return fake
    play()
    return play


def hidden(page: str, name: str) -> str:
    return re.search(rf'name="{name}" value="([^"]*)"', page)[1]


def start(client, model, *before, proposal=PROPOSE) -> int:
    model(*before, proposal)
    seen = hidden(client.get("/agent?requirement=REQ-042").text, "seen")
    done = client.post("/agent", data={"requirement": "REQ-042", "environment": "QA", "seen": seen})
    assert done.status_code == 303
    return int(done.headers["location"].removeprefix("/agent/"))


def decide(client, run_id, action="approve", version="1", reviewer="Test Fixture", **more):
    return client.post(f"/agent/{run_id}/decide",
                       data={"action": action, "version": version, "reviewer": reviewer, **more})


def test_the_start_page_checks_for_free_and_shows_the_price(client, model):
    fake = model()
    page = client.get("/agent?requirement=req-042").text
    assert "Start the agent" in page and "The agent may choose from 1 test" in page and "REQ-042" in page
    for requirement, why in (("REQ-065", "no test is linked"), ("REQ-999", "No requirement REQ-999")):
        page = client.get(f"/agent?requirement={requirement}").text
        assert why.lower() in page.lower() and "Start the agent" not in page
    assert fake.calls == 0


def test_a_run_from_start_to_explained_result(client, model):
    run_id = start(client, model, TRACE)
    page = client.get(f"/agent/{run_id}").text
    assert "The agent wants to run a test" in page and "TC-0058" in page and "build-2127" in page
    assert "Latest build." in page and "Decide by" in page and "Found 1 test it may run" in page
    assert 'name="action" value="approve">Approve' in page and 'name="action" value="reject">Reject' in page
    assert hidden(page, "version") == "1"
    hub = client.get("/agent").text
    assert "1 run waiting for a person" in hub and f'href="/agent/{run_id}"' in hub
    assert re.search(r'Test agent</span><span class="count">1<', client.get("/ask").text)

    model("RESULT", DONE)
    done = decide(client, run_id, note="go")
    assert done.status_code == 303 and "reviewer=Test%20Fixture" in done.headers["set-cookie"]
    page = client.get(done.headers["location"]).text
    assert "Test Fixture approved the run" in page and "Note: go" in page and "The mock run returned fail" in page
    assert SUMMARY in page and "Written by AI" in page and "EX-00173" in page
    assert "changes no readiness decision" in page and 'value="approve"' not in page
    assert client.get(f"/agent/{run_id}").status_code == 200 and count(AgentExecution, read(run_id)) == 1


def test_a_second_start_is_refused_and_links_to_the_run(client, model):
    seen = hidden(client.get("/agent?requirement=REQ-042").text, "seen")
    run_id = start(client, model)
    fake = model()
    again = client.post("/agent", data={"requirement": "REQ-042", "environment": "QA", "seen": seen})
    assert again.status_code == 409 and "Nothing was started" in again.text
    assert f'href="/agent/{run_id}">Open run' in again.text and fake.calls == 0
    decide(client, run_id, "reject")            # over, but the old page still can't start another
    again = client.post("/agent", data={"requirement": "REQ-042", "environment": "QA", "seen": seen})
    assert again.status_code == 409 and "newer run" in again.text and fake.calls == 0


def test_a_rejection_pays_nothing_and_ends_the_run(client, model):
    run_id = start(client, model)
    fake = model()
    assert decide(client, run_id, "reject", note="wrong build").status_code == 303
    page = client.get(f"/agent/{run_id}").text
    assert "Test Fixture rejected the run" in page and "wrong build" in page and "Nothing ran" in page
    assert fake.calls == 0 and count(AgentExecution, read(run_id)) == 0


def test_approving_twice_runs_and_pays_once(client, model):
    run_id = start(client, model)
    fake = model("RESULT", DONE)
    assert decide(client, run_id).status_code == 303
    again = decide(client, run_id)
    assert again.status_code == 409 and "already done" in again.text and SUMMARY in again.text
    assert fake.calls == 2 and count(AgentApproval, read(run_id)) == 1


def test_changed_warnings_need_a_second_look(client, model):
    run_id = start(client, model)
    fake = model()
    with new_recorded_run("build-9999", "2099-01-01"):
        for version in ("1", "1", "x", ""):              # the first try, then pages that are out of date
            assert decide(client, run_id, version=version).status_code == 303
            page = client.get(f"/agent/{run_id}").text
            assert "look again" in page and "EX-NEW" in page and hidden(page, "version") == "2"
        assert fake.calls == 0 and count(AgentApproval, read(run_id)) == 0
        model("RESULT", DONE)
        decide(client, run_id, version="2")
    assert read(run_id).state == agent.COMPLETE


def test_an_expired_run_offers_no_decision(client, model):
    run_id = start(client, model)
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE agent_pause SET expires_at = now() WHERE agent_run_id = :id"), {"id": run_id})
    page = client.get(f"/agent/{run_id}").text
    assert "Expired" in page and "24 hours" in page and 'value="approve"' not in page
    assert decide(client, run_id).status_code == 303
    assert read(run_id).state == EXPIRED and count(AgentApproval, read(run_id)) == 0
    assert "waiting for a person" not in client.get("/agent").text


def test_an_approved_run_can_be_continued_once(client, model):
    """The app stopped between the approval and the paid step."""
    run_id = start(client, model)
    agent_runs.decide_run(run_id, YES, version=1)
    assert read(run_id).state == APPROVED
    page = client.get(f"/agent/{run_id}").text
    assert "Continue the run" in page and "The mock run returned fail" in page
    fake = model("RESULT", DONE)
    assert client.post(f"/agent/{run_id}/continue").status_code == 303
    assert SUMMARY in client.get(f"/agent/{run_id}").text
    assert client.post(f"/agent/{run_id}/continue").status_code == 409 and fake.calls == 2


def test_a_failed_call_and_a_withheld_summary_say_so(client, model):
    run_id = start(client, model)
    model(ConnectionError("secret detail"))
    decide(client, run_id)
    page = client.get(f"/agent/{run_id}").text
    assert "AI call failed" in page and "result above still stands" in page and "secret" not in page

    run_id = start(client, model)
    model("RESULT", turn(text="All good, ready to release."))
    decide(client, run_id)
    page = client.get(f"/agent/{run_id}").text
    assert "explanation was withheld" in page and "ready to release" not in page and "The agent explained it" not in page


def test_a_test_that_became_ineligible_says_why(client, model):
    run_id = start(client, model)
    change = ("UPDATE test_case SET status = '{}' WHERE external_id = 'TC-0058' "
              "AND project_id = (SELECT id FROM project WHERE key = 'REFERENCE')")
    with data_change(change.format("NEEDS_REVIEW"), change.format("ACTIVE")):
        decide(client, run_id)
    page = client.get(f"/agent/{run_id}").text
    assert "Test not allowed" in page and "NEEDS_REVIEW" in page and "approved the run" not in page


def test_working_and_interrupted_runs(client, model):
    with get_engine().begin() as conn:
        run_id = conn.execute(insert(AgentRun).values(
            project="REFERENCE", requirement="REQ-042", environment="QA", prompt_version="p",
            state=agent.RUNNING).returning(AgentRun.id)).scalar_one()
    dead = client.get(f"/agent/{run_id}")
    assert "Interrupted" in dead.text and "refresh" not in dead.headers
    with agent.working(get_engine(), lambda conn: run_id):
        live = client.get(f"/agent/{run_id}")
    assert "The agent is working" in live.text and live.headers["refresh"]


@pytest.mark.parametrize("bad, why", [({"reviewer": "  "}, "Enter your name"), ({"action": "maybe"}, "Choose approve")])
def test_a_decision_needs_a_name_and_a_choice(client, model, bad, why):
    run_id = start(client, model)
    refused = decide(client, run_id, **{"note": "my note", **bad})
    assert refused.status_code == 409 and why in refused.text and "my note" in refused.text
    assert read(run_id).state == WAITING


def test_another_site_cannot_start_decide_or_continue(client, model):
    run_id = start(client, model)
    fake, evil = model(), {"origin": "http://evil.test"}
    for path in ("/agent", f"/agent/{run_id}/decide", f"/agent/{run_id}/continue"):
        assert client.post(path, data={"action": "approve", "version": "1", "reviewer": "x"},
                           headers=evil).status_code == 403
    assert fake.calls == 0 and read(run_id).state == WAITING


def test_unknown_runs_are_404(client, model):
    for path in ("/agent/0", "/agent/99999999999", "/agent/abc"):
        assert client.get(path).status_code == 404
    assert decide(client, 0).status_code == client.post("/agent/0/continue").status_code == 404


def test_every_state_has_wording():
    for name in ("COMPLETE", "REJECTED", "NO_EVIDENCE", "NOTHING_TO_RUN", "LIMIT_REACHED", "INCOMPLETE", "FAILED", "RUNNING"):
        assert getattr(agent, name) in agent_pages.STATES
    for name in ("WAITING", "APPROVED", "EXPIRED", "NO_LONGER_ELIGIBLE", "INTERRUPTED"):
        assert getattr(agent_runs, name) in agent_pages.STATES


def test_every_past_run_opens(client):
    with get_engine().connect() as conn:
        for run in agent_runs.list_runs(conn):
            assert client.get(f"/agent/{run.id}").status_code == 200, run.id


def test_requirements_with_an_eligible_test_link_here(client):
    link = 'href="/agent?requirement={}"'
    assert link.format("REQ-042") in client.get("/p/REFERENCE/items/REQ-042").text
    assert link.format("REQ-065") not in client.get("/p/REFERENCE/items/REQ-065").text


def test_readiness_pages_do_not_change(client, model):
    def shown():
        return [re.search(r"<main.*</main>", client.get(p).text, re.DOTALL)[0]
                for p in ("/p/REFERENCE/releases", "/p/REFERENCE/releases/R27.01", "/p/REFERENCE/releases/R26.10")]
    before = shown()
    run_id = start(client, model)
    model("RESULT", DONE)
    decide(client, run_id)
    assert read(run_id).state == agent.COMPLETE and shown() == before


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
@pytest.mark.parametrize("action, spins", [("approve", True), ("reject", False), (None, True)])
def test_the_page_sends_a_decision_once_and_shows_progress_only_when_the_agent_works(action, spins):
    """agent.js in a stand-in browser. None is a form with no choice, such as Start the agent."""
    script = Path(__file__).parents[1] / "src/delivery_assurance/web/static/agent.js"
    run = """
const [file, action] = process.argv.slice(1);
const on = {}, shown = [], buttons = [{ disabled: false }, { disabled: false }];
const progress = { replaceChildren: (...parts) => shown.push(parts) };
const form = { dataset: { message: "Working" }, querySelectorAll: () => buttons, querySelector: () => progress,
               addEventListener: (name, f) => (on[name] = f) };
globalThis.FormData = class { get() { return action || null; } };
globalThis.document = { querySelectorAll: () => [form], createElement: () => ({ setAttribute() {} }) };
globalThis.addEventListener = () => {};
eval(require("fs").readFileSync(file, "utf8"));
let stopped = 0;
const event = { preventDefault: () => stopped++ };
on.submit(event);
const first = [stopped, buttons[0].disabled];
on.submit(event);
setTimeout(() => console.log(JSON.stringify([...first, stopped, shown.length, buttons.every((b) => b.disabled)])), 5);
"""
    out = subprocess.run(["node", "-e", run, str(script), action or ""], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == [0, False, 1, int(spins), True]
