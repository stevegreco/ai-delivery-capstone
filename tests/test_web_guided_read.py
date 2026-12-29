"""W8-17: the Guided pages that explain. What they say must come from stored records. No LLM calls."""

import json
from types import SimpleNamespace as Made

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from delivery_assurance.ai_quality import quality
from delivery_assurance.review import approve
from delivery_assurance.review_tests import approve_test
from delivery_assurance.web import agent_pages, ask
from delivery_assurance.web.app import app
from delivery_assurance.web.nav import guided_href
from delivery_assurance.web.quality import by_who
from test_review import candidate
from test_review_tests import generated
from test_web_guided import AT, client, conn, database, decide, plain  # noqa: F401  (fixtures)

# ruff: noqa: F811
DEMO = "/guided/p/DEMO/D27.01"


def test_a_trail_runs_from_the_first_wording_to_what_is_still_to_come(client, conn):
    decision, ac = approve(conn, candidate(conn), "Dana Lee", note="Doc 06 names the target")
    page = plain(client.get(f"{AT}/trail/{ac}").text)
    steps = ["First wording", "AI wrote it again, from 1 source", "Dana Lee approved it", "Doc 06 names the target",
             "Still to come", "A test that a person approves"]
    assert [page.index(s) for s in steps] == sorted(page.index(s) for s in steps)

    test = generated(conn, requirement="REQ-014", source_ac=ac, title="Latency stays low")
    page = client.get(f"{AT}/trail/{ac}").text
    assert "AI drafted one test from it" in page and f'href="{AT}/decide/T{test}"' in page
    decide(client, f"T{test}")
    page = plain(client.get(f"{AT}/trail/{ac}").text)
    assert "Dana Lee approved it on" in page and "Someone has to run the test" in page

    first = client.get(f"{AT}/trail/AC-0044").text                  # the old wording leads to the new one
    assert "A clearer version is approved" in first and f'href="{AT}/trail/{ac}"' in first


def test_a_trail_never_calls_a_stale_test_proof(client):
    page = plain(client.get(f"{DEMO}/trail/AC-901").text)
    assert "Someone has to check the test against the changed rule" in page
    assert "A test has shown that it works" not in page
    assert client.get(f"{AT}/trail/AC-9999").status_code == 404


def test_a_change_shows_what_old_tests_check_next_to_the_rule_now(client):
    page = plain(client.get(f"{DEMO}/changes/CR-901").text)
    assert "Two passing tests may prove the old rule" in page
    assert page.index("within 30 days of delivery is accepted") < page.index("within 14 days of delivery for standard")
    assert "Last passed on 2026-12-01, 7 days before CR-901 was requested." in page
    assert "Two approved criteria have no test yet" in page and "AC-902" in page and "AC-903" in page
    assert "/draft/" not in client.get(f"{DEMO}/changes/CR-901").text       # not the project AI drafts for
    assert f'href="{DEMO}/changes"' in client.get(DEMO).text
    assert client.get(f"{AT}/changes/CR-9999").status_code == 404


@pytest.mark.parametrize("project, release", [("REFERENCE", "R26.10"), ("SET_A", "R24.11"), ("SET_C", "Train-7")])
def test_the_list_of_changes_opens_for_every_project(client, project, release):
    assert client.get(f"/guided/p/{project}/{release}/changes").status_code == 200


def test_a_question_with_an_id_gets_records_and_any_question_costs_nothing_yet(client, monkeypatch):
    monkeypatch.setattr(ask, "ground", lambda *a, **k: pytest.fail("a search must not call a model"))
    named = client.get(f"{AT}/ask", params={"q": "What tests does REQ-021 need for R26.10?"}).text
    assert "Your records can answer this, free" in named and 'href="/p/REFERENCE/items/REQ-021"' in named
    assert 'variant="secondary">Have AI answer' in named
    policy = client.get(f"{AT}/ask", params={"q": "Which defects block a release?"}).text
    assert "Your records can answer" not in policy and 'variant="primary">Have AI answer' in policy
    assert client.get(f"{AT}/ask", params={"q": " "}).headers["location"] == AT
    assert client.get(f"{DEMO}/ask", params={"q": "x"}).status_code == 404


def test_an_answer_names_its_sources_its_doubts_and_its_cost(monkeypatch):
    # The app's real connections: the answer uses its own, which would wait for the fixture's.
    client = TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"})
    call = Made(model="m", cost_usd=0.0125, call_id=1)

    def fake(pack, *args, **kwargs):
        return Made(status="FLAGGED", pack=pack, error=None, output_id=7, answer_call=call, judge_call=call, problems=[],
                    answer=Made(claims=[Made(text="A timeout proves nothing.", cites=[1])], not_covered=["Refund timing"]),
                    verdicts=[Made(claim=1, verdict="PARTIAL", reason="Half of it.")])

    monkeypatch.setattr(ask, "ground", fake)
    page = client.post(f"{AT}/ask", data={"q": "What happens after a timeout?"}).text
    assert 'href="#pack-1"' in page and 'id="pack-1"' in page and "Half of it." in page
    assert "Check this answer before you use it" in page and "Refund timing" in page and "Cost: $0.0250" in page
    assert client.post(f"{AT}/ask", data={"q": " "}).status_code == 400


def test_trust_shows_the_saved_numbers(client, conn):
    page, q = plain(client.get(f"{AT}/trust").text), quality(conn)
    split = by_who(q)
    assert f"{split['model_passed']} of {split['model']}" in page and f"{split['rules_passed']} of {split['rules']}" in page
    missed = [s for s in q["scenarios"] if s["cost_usd"] and not s["passed"]]
    assert missed and page.count("questions that AI answered") == 1
    assert f"AI got wrong {missed[0]['question'][:30]}" in page


@pytest.mark.parametrize("outcome, says", [("FAIL", "A team has to look into the failed test"),
                                           ("BLOCKED", "Someone has to run the test again")])
def test_a_trail_tells_a_failed_test_from_one_that_never_ran(client, conn, outcome, says):
    conn.execute(text("UPDATE test_execution SET outcome = :o WHERE test_case_id = "
                      "(SELECT id FROM test_case WHERE external_id = 'TC-0006')"), {"o": outcome})
    page = plain(client.get(f"{AT}/trail/AC-0008").text)
    assert says in page and "A test has shown" not in page


def test_undated_passes_are_not_called_older_than_the_change(client):
    page = plain(client.get("/guided/p/SET_C/Train-7/changes/CR-901").text)
    assert "nothing shows it was after the change" in page and "These passed before the rule changed" not in page
    assert "Their rule changed after they last passed" not in client.get("/guided/p/SET_C/Train-7").text


@pytest.mark.parametrize("status, answered, says, never", [
    ("ERROR", True, "This answer wasn’t checked", "Nothing was answered"),
    ("ERROR", False, "Nothing was answered", "wasn’t checked"),
    ("BLOCKED", True, "Don’t use this answer", "Nothing was answered")])
def test_an_unchecked_answer_never_claims_a_check(monkeypatch, status, answered, says, never):
    client = TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"})
    call = Made(model="m", cost_usd=0.01, call_id=1)
    monkeypatch.setattr(ask, "ground", lambda pack, *a, **k: Made(
        status=status, pack=pack, error=None, output_id=7, answer_call=call, judge_call=None, problems=[],
        verdicts=[], answer=Made(claims=[Made(text="A claim.", cites=[1])], not_covered=[]) if answered else None))
    page = client.post(f"{AT}/ask", data={"q": "What happens after a timeout?"}).text
    assert says in page and never not in page and "A second AI call found" not in page


def test_an_unknown_release_is_refused_before_anything_is_paid(monkeypatch):
    client = TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"})
    monkeypatch.setattr(ask, "ground", lambda *a, **k: pytest.fail("this would have been paid for"))
    monkeypatch.setattr(agent_pages, "save_start", lambda *a, **k: pytest.fail("this would have been paid for"))
    monkeypatch.setattr(agent_pages, "save_decision", lambda *a, **k: pytest.fail("this would have been paid for"))
    monkeypatch.setattr(agent_pages, "save_continue", lambda *a, **k: pytest.fail("this would have been paid for"))
    for path in ("/ask", "/agent", "/agent/1/decide", "/agent/1/continue"):
        assert client.post(f"/guided/p/REFERENCE/R99{path}", data={"q": "x"}).status_code == 404


def test_the_switch_knows_every_projects_criteria():
    assert guided_href("/p/SET_C/items/MBS-001-AC1", "SET_C", "Train-7").endswith("/Train-7/trail/MBS-001-AC1")
    assert guided_href("/p/SET_C/items/MBS-001", "SET_C", "Train-7") == "/guided/p/SET_C/Train-7"


def test_the_trail_of_an_approved_test_is_a_404(client, conn):
    _, test = approve_test(conn, generated(conn), "Dana Lee")
    assert client.get(f"{AT}/trail/{test}").status_code == 404


def only(conn, status: str) -> None:
    """No active test but the ones this test makes, whatever this database holds."""
    conn.execute(text("UPDATE test_case SET status = :s"), {"s": status})


def copy(conn, table: str, where: str, test: str, **changes) -> None:
    """A second row like an existing one, with these fields changed."""
    conn.execute(text(f"""INSERT INTO {table} SELECT (jsonb_populate_record(x, CAST(:changes AS jsonb))).*
        FROM {table} x WHERE {where} ORDER BY id LIMIT 1"""), {"t": test, "changes": json.dumps(changes)})


def test_a_test_on_an_inactive_link_proves_nothing(client, conn):
    only(conn, "NEEDS_REVIEW")
    # Links are all ACTIVE today, by a check in the schema. Trail must not depend on that: coverage doesn't.
    conn.execute(text("ALTER TABLE trace_link DROP CONSTRAINT ck_trace_link_status"))
    _, test = approve_test(conn, generated(conn), "Dana Lee")
    its = "test_case_id = (SELECT id FROM test_case WHERE external_id = :t)"
    core_id = conn.execute(text("SELECT id FROM test_case WHERE external_id = :t"), {"t": test}).scalar_one()
    copy(conn, "test_execution", "CAST(:t AS text) IS NOT NULL", test, id=10**8, external_id="EX-TEST",
         test_case_id=core_id, outcome="PASS", executed_at="2027-01-01T00:00:00Z")

    def trail() -> str:
        return plain(client.get(f"{AT}/trail/AC-0092").text)

    assert "A test has shown that it works" in trail() and trail().count(f"{test} passed") == 1
    conn.execute(text(f"UPDATE trace_link SET status = 'INACTIVE' WHERE {its}"), {"t": test})
    assert "A test has shown that it works" not in trail() and f"{test} passed" not in trail()
    assert "A test that a person approves" in trail() and "Have AI draft one" in trail()
    copy(conn, "trace_link", its, test, id=10**8, external_id="TR-TEST", status="ACTIVE")
    assert "A test has shown that it works" in trail() and trail().count(f"{test} passed") == 1   # counted once


def test_a_trail_offers_new_drafts_once_all_are_rejected(client, conn):
    only(conn, "NEEDS_REVIEW")
    first = generated(conn)
    offer = f'href="{AT}/draft/test/AC-0092">Have AI draft one'
    assert offer not in client.get(f"{AT}/trail/AC-0092").text
    decide(client, f"T{first}", action="reject")
    assert offer in client.get(f"{AT}/trail/AC-0092").text


def test_a_failed_answer_still_shows_what_it_cost(monkeypatch):
    client = TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"})
    call = Made(model="m", cost_usd=0.0125, call_id=1)
    monkeypatch.setattr(ask, "ground", lambda pack, *a, **k: Made(
        status="ERROR", pack=pack, error="MalformedOutput: cut off", output_id=7, answer_call=call, judge_call=None,
        problems=[], verdicts=[], answer=None))
    page = client.post(f"{AT}/ask", data={"q": "What happens after a timeout?"}).text
    assert "Nothing was answered" in page and "Cost: $0.0125" in page
