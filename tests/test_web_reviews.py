"""W8-05: the review pages. Every test runs in one transaction that is rolled back, so no
draft or decision made here persists. No LLM calls."""

import re
from contextlib import contextmanager
from functools import partial

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, text

from delivery_assurance.db import get_engine
from delivery_assurance.drafting_runs import DraftingRun
from delivery_assurance.review import approve
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_tests import approve_test
from delivery_assurance.web.app import app
from delivery_assurance.review_queue import decisions, requested, stale_approvals
from delivery_assurance.web.core import db, mark_gaps, writer
from delivery_assurance.web.reviews import load_draft, waiting
from test_golden_match import scored
from test_review import candidate as sample_candidate
from test_review_tests import generated as sample_test


@pytest.fixture
def conn():
    with get_engine().connect() as c:
        tx = c.begin()
        ensure_review_tables(c)
        yield c
        tx.rollback()


def asked_for(conn, table, id_):
    """As if someone asked for it: the call says it was drafted from Claude. Others go under Other drafts."""
    conn.execute(text(f"""UPDATE llm_call SET workflow = 'assistant-drafting' WHERE id = (
        SELECT g.answer_call_id FROM grounded_output g JOIN {table} c ON c.grounded_output_id = g.id
        WHERE c.id = :id)"""), {"id": id_})
    return id_


def candidate(conn, **made):
    return asked_for(conn, "ac_candidate", sample_candidate(conn, **made))


def generated(conn, **made):
    return asked_for(conn, "test_candidate", sample_test(conn, **made))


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


def test_queue_splits_the_two_jobs_and_says_what_each_draft_needs(client, conn):
    test = generated(conn, check="FLAGGED")
    broken = generated(conn, source_ac="AC-0185", requirement="REQ-059", expected_result="returns <code>")
    ac = candidate(conn)
    page = client.get("/review").text
    criteria, tests = page.split('id="job-test"')
    assert f'href="/review/{ac}"' in criteria and f'href="/review/T{test}"' in tests
    assert f'href="/review/T{broken}"' in tests and "returns <code>" not in page
    assert "The expected result has a placeholder" in tests and "Needs a fix" in tests

    one_ac = client.get("/review?type=test&ac=AC-0092").text      # where a drafting run leads
    assert f'href="/review/T{test}?type=test&amp;ac=AC-0092"' in one_ac       # the filters go along
    assert f'href="/review/{ac}' not in one_ac and 'href="/review">Show all' in one_ac


def test_drafts_that_can_unblock_a_release_come_first(client, conn):
    conn.execute(text("DELETE FROM trace_link WHERE origin <> 'HUMAN'"))
    generated(conn)                                                         # REQ-030 has an active test
    test = generated(conn, requirement="REQ-059", source_ac="AC-0185")      # REQ-059 blocks R26.10
    drafts = [d for d in waiting(conn) if d.kind == "test"]
    blocking = [bool(d.standing["blocks"]) for d in drafts]
    assert blocking == sorted(blocking, reverse=True)
    assert next(d for d in drafts if d.ref == f"T{test}").standing["blocks"] == ["R26.10"]
    tests = client.get("/review").text.split('id="job-test"')[1]
    assert "Start here:" in tests and "REQ-059" in tests.split("Pick from")[0]


@pytest.mark.parametrize("made, verdict", [
    (dict(), "ready"),
    (dict(check="FLAGGED", questions=["Which code?"]), "ready"),
    (dict(expected_result="returns <code>"), "fix"),
    (dict(check="BLOCKED", problems=[{"problem": "UNSOURCED_NUMBER", "detail": "9"}]), "fix"),
    (dict(check="BLOCKED", problems=[{"problem": "NO_CITATION", "detail": "x"}]), "reject"),
])
def test_the_page_offers_only_what_the_rules_allow(client, conn, made, verdict):
    d = load_draft(conn, f"T{generated(conn, **made)}")
    assert d.verdict == verdict and (verdict == "ready") == (not d.state.blockers())
    page = client.get(f"/review/{d.ref}").text
    assert ('name="action" value="approve"' in page) == (verdict == "ready")
    assert ("editing=1" in page) == (verdict != "reject")
    assert 'name="action" value="reject"' in page


def test_the_page_names_a_reason_whenever_a_note_is_needed(conn):
    for d in [load_draft(conn, f"T{generated(conn)}"), load_draft(conn, str(candidate(conn))),
              load_draft(conn, f"T{generated(conn, check='FLAGGED')}"),
              load_draft(conn, f"T{generated(conn, preconditions='a <card> exists')}"),
              load_draft(conn, f"T{generated(conn, questions=['Which code?'])}"),
              load_draft(conn, str(candidate(conn, check="FLAGGED"))),
              load_draft(conn, str(candidate(conn, label="AMBIGUOUS"))), *waiting(conn)]:
        assert bool(d.look_at(None)) == bool(d.state.note_reasons()), d.ref


def test_golden_scoring_drafts_stay_out_of_the_queue(client, conn):
    test = generated(conn, status="EVAL")
    assert f'href="/review/T{test}"' not in client.get("/review").text


def test_draft_page_shows_the_ac_the_cited_text_and_the_questions(client, conn):
    test = generated(conn, questions=["Which status code?"])
    page = client.get(f"/review/T{test}").text
    assert 'href="/p/REFERENCE/items/AC-0092"' in page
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
    assert client.get(f"/p/REFERENCE/items/{made['external_id']}").status_code == 200
    assert 'value="Ana Ruiz"' in client.get(f"/review/{candidate(conn)}").text   # remembered


def test_a_decision_opens_the_next_draft_of_its_kind_and_the_queue_after_the_last(client, conn):
    only = "type=test&ac=AC-0092"
    generated(conn), generated(conn)                # an older run: replaced by the one below
    test = generated(conn)
    generated(conn, requirement="REQ-059", source_ac="AC-0185")
    ac = candidate(conn)
    queue = client.get("/review").text
    for ref, kind in ((f"T{test}", r"T\d+"), (str(ac), r"\d+")):
        order = re.findall(rf'<li><a href="/review/({kind})"', queue)
        here = order.index(ref)
        following = (order[here + 1:] + order[:here] + [None])[0]
        page = client.get(f"/review/{ref}").text
        assert f"{here + 1} of {len(order)}</strong>" in page
        if following:
            assert f'href="/review/{following}">Skip<' in page
        response = post(client, ref, action="reject", note="dup")
        assert response.headers["location"].startswith(
            f"/review/{following}?recorded=" if following else "/review?recorded=")
        assert f"Recorded for {ref}" in client.get(response.headers["location"]).text

    # Working through one AC, only its drafts come next, and this is the only one.
    test = generated(conn)
    page = client.get(f"/review/T{test}?{only}").text
    assert "1 of 1</strong>" in page and ">Skip<" not in page
    last = client.post(f"/review/T{test}/decide?{only}",
                       data={"seen": 0, "reviewer": "Ana Ruiz", "action": "reject", "note": "dup"})
    assert last.headers["location"].startswith(f"/review?{only}&recorded=")
    assert "That was the last one here" in client.get(last.headers["location"]).text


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
    assert "After checking 1 of 2" in page and "never times out" in page and ">Fail<" in page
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
    draft = generated(conn)
    for url, forms in ((f"/review/T{draft}", 1), (f"/review/T{draft}?editing=1", 2),
                       (f"/review/golden/{call}", 2)):
        page = client.get(url).text
        assert page.count('name="reviewer"') == page.count("isn't proof of who you are") == forms


def test_an_approval_turns_stale_when_its_requirement_changes(client, conn):
    ac, test = candidate(conn), generated(conn)
    made = {approve(conn, ac, "Ana Ruiz")[1]: "REQ-014", approve_test(conn, test, "Ana Ruiz")[1]: "REQ-030"}
    page = client.get("/review/stale").text
    assert not [item for item in made if item in page]
    conn.execute(text("UPDATE requirement SET version = '9.9' WHERE external_id = ANY(:r)"),
                 {"r": list(made.values())})
    page = client.get("/review/stale").text
    for item, requirement in made.items():
        assert f'href="/p/REFERENCE/items/{item}"' in page and f'href="/p/REFERENCE/items/{requirement}"' in page
    assert "v9.9" in page and f'href="/review/{ac}"' in page and f'href="/review/T{test}"' in page


def test_an_approval_turns_stale_when_a_change_comes_after_it(client, conn):
    # W6-01 D7: an agreed change requested on or after the approval day flags it, without
    # a version change. The dataset's changes predate every real approval, so one is moved.
    ac = candidate(conn)
    item = approve(conn, ac, "Ana Ruiz")[1]                  # on REQ-014
    assert item not in client.get("/review/stale").text
    conn.execute(text("""UPDATE requirement_change SET status = 'PROPOSED', requested_date = current_date,
                         requirement_id = (SELECT id FROM requirement WHERE external_id = 'REQ-014')
                         WHERE external_id = 'CR-001'"""))
    assert item not in client.get("/review/stale").text     # PROPOSED changes don't count (D3)
    conn.execute(text("UPDATE requirement_change SET status = 'APPROVED' WHERE external_id = 'CR-001'"))
    page = client.get("/review/stale").text
    assert f'href="/p/REFERENCE/items/{item}"' in page and "CR-001 requested" in page
    stale = [r for r in stale_approvals(conn) if r["external_id"] == item]
    assert [(r["version_changed"], r["change_id"]) for r in stale] == [(False, "CR-001")]


def test_the_review_pages_link_to_each_other(client):
    for path in ("/review", "/review/history", "/review/stale"):
        page = client.get(path).text
        assert f'<a href="{path}" aria-current="page">' in page
        assert 'href="/review/stale"' in page


def test_the_forms_and_the_edit_link_lead_back_to_their_draft(client, conn):
    ref = f"T{generated(conn)}"
    page = client.get(f"/review/{ref}?ac=AC-0092").text
    assert f'action="/review/{ref}/decide?ac=AC-0092"' in page
    assert f'href="/review/{ref}?ac=AC-0092&amp;editing=1#draft"' in page
    assert f'action="/review/{ref}/edit"' in client.get(f"/review/{ref}?editing=1").text


def test_marking_a_placeholder_escapes_the_rest():
    assert mark_gaps("<b>1</b> & <max retries>") == ('<mark class="gap">&lt;b&gt;</mark>1&lt;/b&gt; &amp; '
                                                     '<mark class="gap">&lt;max retries&gt;</mark>')


def test_open_questions_are_in_plain_view_beside_the_decision(client, conn):
    asked = ["Which code is returned?", "What timeout applies?"]
    for ref in (f"T{generated(conn, questions=asked)}", str(candidate(conn, questions=asked))):
        page = client.get(f"/review/{ref}").text
        beside, decide = page[page.index('id="questions"'):].split('id="decide"')
        assert page.count(asked[0]) == 1 and all(q in beside for q in asked)
        assert '<ds-link href="#questions">2 questions are still open</ds-link>' in decide
    none = client.get(f"/review/T{generated(conn)}").text
    assert "#questions" not in none and 'id="questions"' not in none


def test_a_closed_draft_keeps_its_questions_with_the_evidence(client, conn):
    page = client.get(f"/review/T{generated(conn, questions=['What timeout applies?'], status='REJECTED')}").text
    assert "What timeout applies?" in page and 'id="questions"' not in page


def test_drafts_nobody_asked_for_wait_behind_one_link(client, conn):
    def count():
        return int((re.search(r"(\d+) AI drafts? to check", client.get("/review").text) or [0, 0])[1])
    before = count()
    asked, sample = generated(conn), sample_test(conn, requirement="REQ-059", source_ac="AC-0185")
    front, others = client.get("/review").text, client.get("/review?other=1").text
    assert count() == before + 1
    assert re.search(rf'href="/review" aria-current="page">.*?class="count[^>]*>{before + 1}<', front, re.S)   # the sidebar
    assert f'href="/review/T{asked}"' in front and f"/review/T{sample}" not in front
    assert "Other drafts (" in front and 'href="/review?other=1"' in front
    assert f'href="/review/T{sample}?other=1"' in others and f"/review/T{asked}" not in others
    # A link from a requirement opens it among the others, and one criterion's list leaves nothing out.
    assert f'action="/review/T{sample}/decide?other=1"' in client.get(f"/review/T{sample}").text
    assert f"/review/T{sample}?ac=AC-0185" in client.get("/review?ac=AC-0185").text
    # Nothing was deleted, and it can still be decided.
    assert post(client, f"T{sample}", action="reject", note="a sample").status_code == 303


def test_an_older_draft_says_there_is_a_newer_one(client, conn):
    old, new = generated(conn), generated(conn)
    assert "There is a newer draft" in client.get(f"/review/T{old}").text
    assert "There is a newer draft" not in client.get(f"/review/T{new}").text
    post(client, f"T{new}", action="reject", note="dup")
    assert "There is a newer draft" not in client.get(f"/review/T{new}").text        # decided, not replaced


def test_a_demo_draft_is_reviewed_here_and_its_test_joins_the_demo(client, conn):
    ref = f"T{generated(conn, requirement='REQ-901', source_ac='AC-902', title='Day 15 is refused')}"
    conn.execute(text("UPDATE test_candidate SET project = 'DEMO' WHERE id = :id"), {"id": int(ref[1:])})
    assert f"/review/{ref}" not in client.get("/review").text                          # the reference project's queue
    page = client.get(f"/review/{ref}").text                                           # from a link: the project follows
    assert "<strong>Demo</strong></span>" in page and 'href="/p/DEMO/items/AC-902"' in page and "This page shows" not in page
    assert f'href="/review/{ref}"' in client.get("/review").text
    assert f'href="/review/{ref}"' in client.get("/p/DEMO/items/REQ-901").text
    assert f'href="/review/{ref}"' in client.get("/p/DEMO/releases/D27.01").text
    done = post(client, ref, action="approve", note="Checked")
    assert done.status_code == 303 and "It's now an active test" in client.get(done.headers["location"]).text
    assert "Day 15 is refused" in client.get("/review/history").text
    assert conn.execute(text("""SELECT p.key FROM test_case t JOIN project p ON p.id = t.project_id
        WHERE t.title = 'Day 15 is refused'""")).scalars().all() == ["DEMO"]
    client.get("/p/REFERENCE/releases")
    assert "Day 15 is refused" not in client.get("/review/history").text


def test_an_app_run_counts_as_asked_for(conn):
    id_ = sample_test(conn)
    assert f"T{id_}" not in requested(conn, "REFERENCE")
    conn.execute(text("""UPDATE llm_call SET trace_id = 'trace-w828' WHERE id = (
        SELECT g.answer_call_id FROM grounded_output g JOIN test_candidate c ON c.grounded_output_id = g.id
        WHERE c.id = :id)"""), {"id": id_})
    conn.execute(insert(DraftingRun).values(kind="test", project="REFERENCE", source_ac="AC-0092", started_by="app",
                                            state="DONE", trace_id="trace-w828", steps=[]))
    assert f"T{id_}" in requested(conn, "REFERENCE")
