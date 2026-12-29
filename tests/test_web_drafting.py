"""The drafting pages: the free preview (W8-06) and the run's own page (W8-16). The model is a fake, so
no LLM calls. Tests that start a run use `live`, the app on its real connections, because the run's
thread has its own; what they write is deleted. The others roll back."""

import re
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, text

from delivery_assurance import drafting_runs as runs
from delivery_assurance.drafting_runs import DraftingRun
from delivery_assurance.grounded_output import GroundedOutput
from delivery_assurance.test_candidate import TestCandidate
from delivery_assurance.web.app import app
from test_drafting_runs import GOOD, SUPPORTED, engine, model  # noqa: F401  (fixtures)
from test_ac_generation import TESTABLE
from test_review import candidate
from test_review_tests import generated
from test_test_generation import make
from test_web_reviews import client, conn  # noqa: F401  (fixtures)

AC = "/draft/ac/AC-0044"
TESTS = "/draft/test/AC-0092"


@pytest.fixture
def live(engine, model):  # noqa: F811
    model.queue = [GOOD, SUPPORTED, TESTABLE]
    return TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"},
                      follow_redirects=False)


def seen(page: str) -> str:
    return re.search(r'name="seen" value="(\d+)"', page)[1]


def begin(live, address=AC, **fields) -> str:
    """Press the paid button on a fresh preview. Returns the address of the run's page."""
    started = live.post(address, data={"seen": seen(live.get(address, params=fields).text), **fields})
    assert started.status_code == 303 and re.fullmatch(r"/draft/runs/\d+", started.headers["location"])
    return started.headers["location"]


def step(html: str, key: str) -> str:
    return re.search(rf'<li class="step" id="step-{key}".*?</li>', html, re.S)[0]


def test_the_preview_shows_evidence_and_cost_and_pays_nothing(client, model):  # noqa: F811
    assert f'href="{AC}"' in client.get("/p/REFERENCE/items/AC-0044").text
    page = client.get(AC).text
    assert "about $0.03" in page and "Rate how testable they are" in page
    assert "DOC-02§2" in client.get(TESTS).text
    assert model.sent == 0


def test_the_preview_warns_about_the_drafts_a_run_would_replace(client, conn):  # noqa: F811
    candidate(conn)
    page = client.get(AC).text
    assert "Replaces 1 undecided draft." in page
    assert 'href="/review?type=ac&ac=AC-0044"' in page


def test_a_run_has_its_own_page_that_leads_to_its_drafts(live, model):  # noqa: F811
    live.cookies.set("reviewer", "Dana%20Lee")
    address = begin(live)
    runs.wait_for_runs()
    page = live.get(address)                       # opened later: the run, not a redirect
    assert page.status_code == 200 and "draft_run.js" not in page.text
    assert 'data-state="DONE"' in page.text and "by Dana Lee" in page.text
    assert "Wrote 2 drafts and 1 open question" in step(page.text, "write")
    drafts = re.search(r'data-next="([^"]+)"', page.text)[1].replace("&amp;", "&")
    assert "2 drafts written from AC-0044" in live.get(drafts).text


def test_a_run_shows_its_step_while_it_goes_and_no_second_button_is_offered(live, model):  # noqa: F811
    model.gate.clear()
    address = begin(live)
    assert model.asked.wait(10)
    page = live.get(address).text
    assert "draft_run.js" in page and 'aria-live="polite"' in page and "You can leave this page" in page
    now = live.get(f"{address}/live")
    assert now.status_code == 200 and now.headers["cache-control"] == "no-store"
    assert "<html" not in now.text and now.text.count('<li class="step"') == 6
    assert 'data-state="RUNNING" data-next="" data-said="Step 2 of 6: Write the criteria."' in now.text
    assert "Found 2 sources" in step(now.text, "evidence") and "Happening now" in step(now.text, "write")
    assert "Waiting" in step(now.text, "judge") and "Spent so far $0.0000" in now.text

    preview, hub = live.get(AC).text, live.get("/draft").text
    assert f'href="{address}"' in preview and 'id="draft"' not in preview
    assert f'href="{address}"' in hub and "Being drafted now" in hub
    assert 'id="draft"' in live.get("/draft/ac/AC-0066").text       # another criterion can still start
    model.gate.set()
    runs.wait_for_runs()
    assert 'data-said="The drafts are ready."' in live.get(f"{address}/live").text
    assert "Being drafted now" not in live.get("/draft").text and 'id="draft"' in live.get(AC).text


def test_a_double_click_opens_one_run_and_the_old_page_cannot_pay_again(live, model):  # noqa: F811
    opened = seen(live.get(AC).text)
    model.gate.clear()
    with ThreadPoolExecutor(2) as pool:
        both = list(pool.map(lambda _: live.post(AC, data={"seen": opened}), range(2)))
    assert {r.status_code for r in both} == {303} and len({r.headers["location"] for r in both}) == 1
    model.gate.set()
    runs.wait_for_runs()
    again = live.post(AC, data={"seen": opened})
    assert again.status_code == 409 and "Nothing was run" in again.text and "has had a new run" in again.text
    assert model.sent == 3


def test_a_failed_run_says_where_and_what_was_spent_and_can_be_tried_again(live, model):  # noqa: F811
    model.queue = [GOOD, ConnectionError("no network")]
    address = begin(live)
    runs.wait_for_runs()
    for page in (live.get(address).text, live.get(f"{address}/live").text):
        assert 'data-state="FAILED"' in page and "No drafts were saved" in page
        assert "The run failed at step “Check the facts”. ConnectionError" in page
        assert "no network" in step(page, "judge") and "Not run" in step(page, "save")
        assert re.search(r"Spent \$0\.\d{4}", page) and f'href="{AC}"' in page
    model.queue = [GOOD, SUPPORTED, TESTABLE]
    assert begin(live) != address
    runs.wait_for_runs()
    assert model.sent == 5


def test_a_run_that_died_stays_and_says_so(live, engine):  # noqa: F811
    with engine.begin() as conn:                   # going, but no process holds its lock  # noqa: F811
        run_id = conn.execute(insert(DraftingRun).values(
            project="REFERENCE", kind="test", source_ac="AC-0092", focus="duplicate payment", started_by="app",
            current_step="evidence", steps=[{"step": "evidence", "state": "RUNNING", "outcome": None,
                                             "started_at": runs.now(), "finished_at": None}])
            .returning(DraftingRun.id)).scalar_one()
    page = live.get(f"/draft/runs/{run_id}").text
    assert 'data-state="INTERRUPTED"' in page and "The app stopped before this run ended" in page
    assert "at step “Read the sources”" in page and "Took" not in page
    assert "Interrupted" in step(page, "evidence") and "draft_run.js" not in page
    assert 'href="/draft/test/AC-0092?focus=duplicate+payment"' in page


def test_stop_ends_a_run_before_its_next_paid_step(live, model):  # noqa: F811
    model.gate.clear()
    address = begin(live)
    assert model.asked.wait(10)
    assert f'action="{address}/stop"' in live.get(address).text
    for _ in range(2):                                        # a second click changes nothing
        assert live.post(f"{address}/stop").headers["location"] == address
    page = live.get(f"{address}/live").text
    assert "It stops before the next paid step." in page and "/stop" not in page
    model.gate.set()
    runs.wait_for_runs()
    page = live.get(address).text
    assert "The run was stopped" in page and "No drafts were saved" in page and model.sent == 1
    model.queue = ["left over"]                               # stopping what has ended does nothing
    assert live.post(f"{address}/stop").status_code == 303 and model.sent == 1
    assert live.post(f"{address}/stop", headers={"origin": "http://evil.test"}).status_code == 403
    assert live.post("/draft/runs/0/stop").status_code == 404


def test_stop_during_or_after_the_last_paid_step_says_it_is_too_late(live, model, engine):  # noqa: F811
    pages, answer = [], model.messages.create

    def create(**request):
        if model.sent == 2:                                   # the third call is the last one paid for
            with engine.begin() as conn:  # noqa: F811
                run = runs.runs_going(conn, "REFERENCE")[0]["id"]
            live.post(f"/draft/runs/{run}/stop")
            pages.append(live.get(f"/draft/runs/{run}/live").text)
        return answer(**request)

    model.messages.create = create
    address = begin(live)
    runs.wait_for_runs()
    assert "already started its last paid step" in pages[0] and "It stops before" not in pages[0]
    live.post(f"{address}/stop")
    assert 'data-state="DONE"' in live.get(address).text and model.sent == 3


def test_a_failure_after_a_stop_is_called_a_failure(live, model):  # noqa: F811
    model.gate.clear()
    model.queue = [ConnectionError("no network")]
    address = begin(live)
    assert model.asked.wait(10)
    live.post(f"{address}/stop")
    model.gate.set()
    runs.wait_for_runs()
    page = live.get(address).text
    assert "The run failed at step" in page and "The run was stopped" not in page


def test_a_finished_run_whose_drafts_are_decided_says_so(live, model, engine):  # noqa: F811
    address = begin(live)
    runs.wait_for_runs()
    assert "The drafts are ready" in live.get(address).text
    with engine.begin() as conn:  # noqa: F811
        conn.execute(text("""UPDATE ac_candidate SET status = 'REJECTED' WHERE grounded_output_id =
            (SELECT output_id FROM drafting_run WHERE id = :id)"""), {"id": int(address.rpartition("/")[2])})
    page = live.get(address).text
    assert "None of its drafts waits for you" in page and "Check the drafts" not in page


def test_the_changed_rule_leads_to_drafting_on_the_demo_project(live, model):  # noqa: F811
    assert "/draft?q=REQ-901" in live.get("/p/DEMO/changes/CR-901").text
    live.cookies.clear()                                      # the criterion says which project it is
    assert "AC-902" in live.get("/draft?q=REQ-901").text and 'href="/draft/test/AC-902"' in live.get("/p/DEMO/items/REQ-901").text
    model.queue = [{"tests": [make(title="A blank <value>")], "open_questions": []}, SUPPORTED]
    address = begin(live, "/draft/test/AC-902")
    runs.wait_for_runs()
    page = live.get(address).text
    drafts = live.get(re.search(r'data-next="([^"]+)"', page)[1].replace("&amp;", "&")).text
    ref = re.search(r'href="/review/(T\d+)', drafts)[1]
    assert "<strong>Demo</strong></span>" in drafts and "AC-902" in live.get(f"/review/{ref}").text


def test_unknown_items_are_404_and_another_site_cannot_spend(live, model):  # noqa: F811
    for address in ("/draft/ac/AC-9999", "/draft/poem/AC-0044", "/draft/runs/0", "/draft/runs/0/live"):
        assert live.get(address).status_code == 404, address
    assert live.post("/draft/ac/AC-9999", data={"seen": 0}).status_code == 404
    opened = seen(live.get(AC).text)
    elsewhere = live.post(AC, data={"seen": opened}, headers={"origin": "http://evil.test"})
    runs.wait_for_runs()
    assert elsewhere.status_code == 403 and model.sent == 0


def test_tests_are_drafted_with_the_focus_that_was_previewed(live, engine, model):  # noqa: F811
    assert f'href="{TESTS}"' in live.get("/p/REFERENCE/items/AC-0092").text
    page = live.get(TESTS, params={"focus": "duplicate payment"}).text
    assert 'name="focus" value="duplicate payment"' in page and "API-003" in page
    model.queue = [{"tests": [make()], "open_questions": []}, SUPPORTED]
    address = begin(live, TESTS, focus="duplicate payment")
    runs.wait_for_runs()
    page = live.get(address).text
    assert "duplicate payment" in page and 'data-state="DONE"' in page
    with engine.connect() as conn:  # noqa: F811
        assert conn.execute(select(GroundedOutput.question).join(
            TestCandidate, TestCandidate.grounded_output_id == GroundedOutput.id)
            .order_by(TestCandidate.id.desc()).limit(1)).scalar_one().startswith("duplicate payment")


def test_tests_need_an_approved_ac(live, model):  # noqa: F811
    assert 'href="/draft/test/AC-0066"' not in live.get("/p/REFERENCE/items/AC-0066").text
    page = live.get("/draft/test/AC-0066").text
    assert "only from an approved criterion" in page and 'id="draft"' not in page
    assert live.post("/draft/test/AC-0066", data={"seen": 0}).status_code == 409
    assert model.sent == 0


def test_scoring_runs_do_not_count_as_a_newer_run(client, conn):  # noqa: F811
    opened = seen(client.get(TESTS).text)
    generated(conn, status="EVAL")
    assert seen(client.get(TESTS).text) == opened
    generated(conn)
    assert seen(client.get(TESTS).text) != opened


def test_draft_hub_lists_uncovered_approved_acs_and_draft_acs(client):  # noqa: F811
    hub = client.get("/draft").text
    assert "Draft with AI" in hub
    assert 'href="/draft/test/' in hub
    assert 'href="/draft/ac/' in hub
    go = client.get("/draft/go", params={"kind": "ac", "ac": "AC-0044"})
    assert go.status_code == 303 and go.headers["location"] == "/draft/ac/AC-0044"
