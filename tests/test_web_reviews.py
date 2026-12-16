"""W8-05: the review pages. Every test runs in one transaction that is rolled back, so no
draft or decision made here persists. No LLM calls."""

import re
from contextlib import contextmanager
from functools import partial

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from delivery_assurance.db import get_engine
from delivery_assurance.review import approve
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_tests import approve_test
from delivery_assurance.web.app import app
from delivery_assurance.review_queue import decisions
from delivery_assurance.web.core import db, writer
from test_golden_match import scored
from test_review import candidate
from test_review_tests import generated


@pytest.fixture
def conn():
    with get_engine().connect() as c:
        tx = c.begin()
        ensure_review_tables(c)
        yield c
        tx.rollback()


@contextmanager
def savepoint(conn):
    """Stands in for the app's own transaction: undone on an error, never really committed."""
    with conn.begin_nested():
        yield conn


@pytest.fixture
def client(conn):
    app.dependency_overrides[db] = lambda: conn
    app.dependency_overrides[writer] = lambda: partial(savepoint, conn)
    yield TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"},
                     follow_redirects=False)
    app.dependency_overrides.clear()


def test_queue_lists_both_kinds_and_says_what_each_needs(client, conn):
    test, ac = generated(conn, check="FLAGGED"), candidate(conn)
    page = client.get("/review").text
    assert f'href="/review/T{test}"' in page and f'href="/review/{ac}"' in page
    only_flagged_tests = client.get("/review?type=test&check=FLAGGED&ac=AC-0092").text
    assert f'href="/review/T{test}?type=test' in only_flagged_tests      # the filters go along
    assert f'href="/review/{ac}' not in only_flagged_tests
    assert "add a note" in only_flagged_tests


def test_golden_scoring_drafts_stay_out_of_the_queue(client, conn):
    test = generated(conn, status="EVAL")
    assert f'href="/review/T{test}"' not in client.get("/review").text


def test_draft_page_shows_the_ac_the_cited_text_and_the_questions(client, conn):
    test = generated(conn, questions=["Which status code?"])
    page = client.get(f"/review/T{test}").text
    assert 'href="/items/AC-0092"' in page
    assert "Replay creates no second charge" in page
    assert "Which status code?" in page
    assert "This source no longer exists" not in page


def test_unknown_draft_is_404(client):
    assert client.get("/review/T999999").status_code == 404
    assert client.get("/review/nope").status_code == 404


def post(client, ref, what="decide", seen=0, reviewer="Ana Ruiz", **fields):
    return client.post(f"/review/{ref}/{what}", data={"seen": seen, "reviewer": reviewer, **fields})


def test_approving_records_the_reviewer_and_creates_the_test(client, conn):
    test = generated(conn)
    response = post(client, f"T{test}", action="approve")
    assert response.status_code == 303
    [made] = decisions(conn, ("test", test))
    assert (made["action"], made["reviewer"]) == ("APPROVE", "Ana Ruiz")
    assert made["external_id"] in client.get(response.headers["location"]).text
    assert client.get(f"/items/{made['external_id']}").status_code == 200
    assert 'value="Ana Ruiz"' in client.get(f"/review/{candidate(conn)}").text   # remembered


def test_a_decision_opens_the_next_draft_and_the_queue_after_the_last(client, conn):
    only = "type=test&ac=AC-0092"
    generated(conn), generated(conn)                # an older run: replaced by the one below
    test = generated(conn)
    ac = candidate(conn)
    queue = client.get("/review").text
    order = re.findall(r'href="/review/(T?\d+)">Read', queue)
    here = order.index(f"T{test}")
    following = (order[here + 1:] + order[:here])[0]
    page = client.get(f"/review/T{test}").text
    assert f"<strong>{here + 1} of {len(order)}</strong>" in page
    assert f'href="/review/{following}">Skip' in page

    # Under filters, only drafts that match come next, and this is the only one that does.
    page = client.get(f"/review/T{test}?{only}").text
    assert "<strong>1 of 1</strong>" in page and "Skip to" not in page
    last = client.post(f"/review/T{test}/decide?{only}",
                       data={"seen": 0, "reviewer": "Ana Ruiz", "action": "reject", "note": "dup"})
    assert last.headers["location"].startswith(f"/review?{only}&recorded=")
    page = client.get(last.headers["location"]).text
    assert f"Recorded for T{test}" in page and "last one matching" in page

    order.remove(f"T{test}")
    here = order.index(str(ac))
    following = (order[here + 1:] + order[:here])[0]
    response = post(client, ac, action="reject", note="dup")
    assert response.headers["location"].startswith(f"/review/{following}?recorded=")
    assert f"Recorded for {ac}" in client.get(response.headers["location"]).text


def test_an_edit_stays_on_its_draft(client, conn):
    test = generated(conn)
    saved = post(client, f"T{test}", "edit", title="Replay is safe")
    assert saved.headers["location"].startswith(f"/review/T{test}?recorded=")
    assert "still needs a decision" in client.get(saved.headers["location"]).text


def test_an_ac_draft_can_be_rejected_with_a_reason(client, conn):
    ac = candidate(conn)
    assert post(client, ac, action="reject").status_code == 409      # no reason given
    assert post(client, ac, action="reject", note="duplicate").status_code == 303
    assert decisions(conn, ("ac", ac))[0]["note"] == "duplicate"


@pytest.mark.parametrize("made, fields, reason", [
    (dict(check="FLAGGED"), dict(action="approve"), "Approving needs a note: check FLAGGED"),
    (dict(expected_result="returns <code>"), dict(action="approve", note="ok"),
     "placeholder in the expected result"),
    (dict(check="BLOCKED", problems=[{"problem": "NO_CITATION", "detail": "x"}]),
     dict(action="approve", note="ok"), "NO_CITATION"),
    (dict(), dict(action="approve", reviewer="  "), "Enter your name"),
    (dict(), dict(note="no choice made"), "Choose approve or reject"),
])
def test_a_refusal_shows_its_reason_keeps_the_note_and_writes_nothing(client, conn, made, fields, reason):
    test = generated(conn, **made)
    response = post(client, f"T{test}", **fields)
    assert response.status_code == 409
    assert reason in response.text and "--note" not in response.text
    assert not decisions(conn, ("test", test))
    if note := fields.get("note"):
        assert note in response.text


def test_a_decision_made_since_the_page_was_opened_stops_the_next_one(client, conn):
    test = generated(conn)
    assert post(client, f"T{test}", "edit", title="Replay is safe").status_code == 303
    stale = post(client, f"T{test}", action="approve", note="looks right")      # still seen=0
    assert stale.status_code == 409 and "after you opened it" in stale.text
    assert [d["action"] for d in decisions(conn, ("test", test))] == ["EDIT"]


def test_an_edit_is_rechecked_and_saving_unchanged_text_is_refused(client, conn):
    test = generated(conn)
    same = dict(title="Replay creates no second charge ", preconditions="an authorized payment exists",
                steps="Submit the request\r\nSubmit it again\r\n",
                expected_result="the existing payment is returned")
    assert "edit changes nothing" in post(client, f"T{test}", "edit", **same).text
    bad = post(client, f"T{test}", "edit", **same | {"expected_result": "returned within 987 ms"})
    assert "can't be approved yet" in client.get(bad.headers["location"]).text
    assert decisions(conn, ("test", test))[0]["check_status"] == "BLOCKED"


def test_another_site_cannot_approve(client, conn):
    test = generated(conn)
    response = client.post(f"/review/T{test}/decide", headers={"origin": "https://evil.example"},
                           data={"seen": 0, "reviewer": "x", "action": "approve"})
    assert response.status_code == 403 and not decisions(conn, ("test", test))


def test_history_lists_every_decision_with_its_note(client, conn):
    test, ac = generated(conn), candidate(conn)
    post(client, f"T{test}", "edit", title="Replay is safe")
    post(client, ac, action="reject", note="duplicate of AC-0044")
    page = client.get("/review/history").text
    assert page.index("duplicate of AC-0044") < page.index("Replay is safe")
    assert f'href="/review/T{test}"' in page and "Ana Ruiz" in page


def judge(client, call, item, seen=0, reviewer="Ana Ruiz", **fields):
    return client.post(f"/review/golden/{call}/{item}", data={"seen": seen, "reviewer": reviewer, **fields})


def test_golden_run_shows_both_results_and_records_a_verdict(client, conn):
    call, tests = scored(conn)
    assert f'href="/review/golden/{call}"' in client.get("/review/golden").text
    assert "not checked yet" in client.get(f"/review/golden/{call}").text
    done = judge(client, call, 2, verdict="DISPUTE", reason="never times out", test="none")
    assert done.status_code == 303
    page = client.get(f"/review/golden/{call}").text
    assert "After checking 1 of 2" in page and "never times out" in page and ">FAIL<" in page
    moved = judge(client, call, 1, verdict="REASSIGN", reason="clearer", test=f"T{tests[2]}")
    assert moved.status_code == 303


def test_golden_refusals_show_why_and_keep_the_reason(client, conn):
    call, _ = scored(conn)
    no_test = judge(client, call, 1, verdict="REASSIGN", reason="another one fits", test="none")
    assert no_test.status_code == 409
    assert "Choose the test" in no_test.text and "another one fits" in no_test.text
    judge(client, call, 1, verdict="AGREE", reason="yes")
    late = judge(client, call, 1, verdict="DISPUTE", reason="no")
    assert late.status_code == 409 and "after you opened the page" in late.text
    assert client.get("/review/golden/999999").status_code == 404
    assert judge(client, call, 9, verdict="AGREE", reason="x").status_code == 404


def test_every_form_says_the_name_is_not_proof(client, conn):
    call, tests = scored(conn)
    for url in (f"/review/T{tests[0]}", f"/review/golden/{call}"):
        page = client.get(url).text
        assert page.count('name="reviewer"') == page.count("isn't proof of who you are") == 2


def test_an_approval_turns_stale_when_its_requirement_changes(client, conn):
    ac, test = candidate(conn), generated(conn)
    made = {approve(conn, ac, "Ana Ruiz")[1]: "REQ-014", approve_test(conn, test, "Ana Ruiz")[1]: "REQ-030"}
    page = client.get("/review/stale").text
    assert not [item for item in made if item in page]
    conn.execute(text("UPDATE requirement SET version = '9.9' WHERE external_id = ANY(:r)"),
                 {"r": list(made.values())})
    page = client.get("/review/stale").text
    for item, requirement in made.items():
        assert f'href="/items/{item}"' in page and f'href="/items/{requirement}"' in page
    assert "v9.9" in page and f'href="/review/{ac}"' in page and f'href="/review/T{test}"' in page


def test_the_review_pages_link_to_each_other(client):
    for path in ("/review", "/review/history", "/review/stale"):
        page = client.get(path).text
        assert f'<a href="{path}" aria-current="page">' in page
        assert 'href="/review/stale"' in page
