"""W8-29: a requirement on one page, and what a person may do about a test there. Everything rolls back,
and nothing is recorded under a real person's name. No LLM calls."""

import re
from datetime import date

import pytest
from sqlalchemy import inspect, text

from delivery_assurance import test_log as log
from delivery_assurance.readiness import assess
from delivery_assurance.review import approve
from delivery_assurance.web.requirement import step_list
from test_review import candidate
from test_web_release import conn, plain  # noqa: F401  (fixture)
from test_review_tests import generated
from test_web_reviews import client  # noqa: F401  (fixture)
from test_web_reviews import conn as database  # noqa: F401  (fixture)

# ruff: noqa: F811
PAGE, ME = "/p/DEMO/items/REQ-901", "Dana Lee"


@pytest.fixture(autouse=True)
def nothing_recorded(conn):
    """The demo as `rebuild-db` leaves it, whatever was recorded in this database by hand."""
    if inspect(conn).has_table("test_log"):
        conn.execute(text("DELETE FROM test_execution WHERE test_log_id IS NOT NULL"))
        conn.execute(text("UPDATE test_case SET status = 'ACTIVE' WHERE status = 'RETIRED'"))
        conn.execute(text("DELETE FROM test_log"))


def rules(conn) -> set[tuple[str, str]]:
    return {(r["rule"], r["item"]) for r in assess(conn, "D27.01", "DEMO").reasons if r["impact"] != "INFO"}


def click(client, test, action, at=PAGE, **fields):
    """What the page's own form sends."""
    form = client.get(at).text.split(f'action="{at}/tests/{test}"', 1)
    last = re.search(r'name="seen" value="(\d+)"', form[1])[1] if len(form) > 1 else "0"
    return client.post(f"{at}/tests/{test}", data={"release": "D27.01", "seen": last, "action": action, "reviewer": ME,
                                                   "note": "Because", **fields})


def test_the_page_has_the_rule_its_criteria_tests_and_defects(client, conn):
    page = plain(client.get(PAGE).text)
    order = ["Refunds may be submitted within 14 days", "by CR-901", "What it means for D27.01", "Acceptance criteria",
             "AC-902", "Tests", "Refund on day 20 is accepted", "Out of date", "Open defects", "Earlier wording"]
    at = [page.index(words, 0 if n < 4 else page.index("Acceptance criteria")) for n, words in enumerate(order)]
    assert at == sorted(at), list(zip(order, at))


def test_a_test_can_be_retired_kept_and_brought_back(client, conn):
    assert f'href="{PAGE}?release=D27.01#test-TC-901"' in client.get("/p/DEMO/releases/D27.01").text      # the next step
    done = click(client, "TC-901", "RETIRE")
    assert done.status_code == 303 and done.headers["location"].startswith(f"{PAGE}?release=D27.01&logged=")
    page = client.get(done.headers["location"]).text
    assert "TC-901 is retired and no longer counts." in page and "Retired by Dana Lee: Because" in page
    assert ("STALE_TEST", "TC-901") not in rules(conn)
    assert click(client, "TC-901", "KEEP").status_code == 303
    assert "Needs a new run" in client.get(PAGE).text and ("STALE_TEST", "TC-901") in rules(conn)
    assert "Record a result" in client.get("/p/DEMO/releases/D27.01").text                      # kept isn't proven
    assert click(client, "TC-901", "RESULT", outcome="PASS", build="build-9002", ran_on=date.today().isoformat()).status_code == 303
    assert ("STALE_TEST", "TC-901") not in rules(conn)
    assert "Recorded by hand by Dana Lee: Because" in client.get(PAGE).text


def approved_test(client, conn, ac, title) -> str:
    """A draft for one criterion, approved with the app's own button. Returns the new test's ID."""
    made = generated(conn, requirement="REQ-901", source_ac=ac, title=title)
    conn.execute(text("UPDATE test_candidate SET project = 'DEMO' WHERE id = :id"), {"id": made})
    seen = re.search(r'name="seen" value="(\d+)"', client.get(f"/review/T{made}").text)[1]
    done = client.post(f"/review/T{made}/decide", data={"seen": seen, "action": "approve", "reviewer": ME, "note": "Checked"})
    assert done.status_code == 303
    return conn.execute(text("SELECT external_id FROM test_case WHERE title = :t"), {"t": title}).scalar_one()


def test_the_demo_release_goes_from_not_ready_to_ready(client, conn):
    """D27.01 with the app's own buttons, following each next step the release page gives."""
    release = "/p/DEMO/releases/D27.01"
    page = client.get(release).text
    assert "4 things to clear" in page and page.count('href="/draft/test/AC-90') == 2
    for test in ("TC-901", "TC-902"):
        assert f'href="{PAGE}?release=D27.01#test-{test}"' in page
        assert click(client, test, "RETIRE").status_code == 303
    assert assess(conn, "D27.01", "DEMO").decision == "BLOCKED"        # no test at all is worse than an old one

    made = [approved_test(client, conn, "AC-902", "Day 15 is refused"), approved_test(client, conn, "AC-903", "Day 31 is refused")]
    assert rules(conn) == {("LATEST_RUN_NOT_RUN", t) for t in made}
    page = client.get(release).text
    for test in made:
        assert f'href="{PAGE}?release=D27.01#test-{test}">Record a result' in page
        assert click(client, test, "RESULT", outcome="PASS", build="build-9002", ran_on=date.today().isoformat()).status_code == 303
    assert assess(conn, "D27.01", "DEMO").decision == "READY"
    assert ">Ready</ds-badge>" in client.get(release).text and "Nothing to clear</h2>" in client.get(release).text


def test_an_old_page_and_a_bad_form_record_nothing(client, conn):
    assert click(client, "TC-901", "RETIRE").status_code == 303
    old = client.post(f"{PAGE}/tests/TC-901", data={"release": "D27.01", "seen": "0", "action": "KEEP", "reviewer": ME, "note": "x"})
    assert old.status_code == 409 and "after you opened the page" in old.text
    bad = click(client, "TC-902", "RESULT", outcome="PASS", build="b-77", ran_on="yesterday")
    assert bad.status_code == 409 and "year-month-day" in bad.text and 'value="b-77"' in bad.text     # nothing typed is lost
    assert click(client, "TC-902", "RETIRE", reviewer="").status_code == 409
    assert click(client, "TC-902", "RETIRE", release="R99").status_code == 404
    assert client.post(f"{PAGE}/tests/TC-902", headers={"origin": "https://evil.example"},
                       data={"release": "D27.01", "seen": "0", "action": "RETIRE", "reviewer": ME, "note": "x"}).status_code == 403
    assert len(log.history(conn, "DEMO")) == 1


def test_nothing_can_be_recorded_in_another_project(client, conn):
    assert '<form method="post"' not in client.get("/p/REFERENCE/items/REQ-009").text
    refused = client.post("/p/REFERENCE/items/REQ-009/tests/TC-0014", data={
        "release": "R26.10", "seen": "0", "action": "RETIRE", "reviewer": ME, "note": "x"})
    assert refused.status_code == 409 and "DEMO only" in refused.text


def test_a_gap_is_named_where_it_is(client, conn):
    page = plain(client.get("/p/REFERENCE/items/REQ-090").text)
    assert "Blocks R26.11" in page and "2 tests written, neither active" in page and "Needs review" in page


def test_opening_a_requirement_does_not_change_the_release_you_picked(client, conn):
    client.get("/p/REFERENCE/releases/R26.10")
    assert "What it means for R27.01" in client.get("/p/REFERENCE/items/REQ-117?release=R27.01").text
    assert client.cookies.get("release-REFERENCE") == "R26.10"


def test_stored_steps_read_as_sentences():
    assert step_list("1. Log in.; 2. Pay; then wait") == ["1. Log in.", "2. Pay; then wait."]
    assert step_list("1. Submit a refund") == ["Submit a refund."] and step_list(None) == []


def test_a_criterion_page_says_which_draft_it_came_from_and_the_old_wording_leads_to_it(client, conn):
    made = candidate(conn)                                      # a clearer version of AC-0044
    _, ac = approve(conn, made, ME, "Doc 06 names the target")
    page = plain(client.get(f"/p/REFERENCE/items/{ac}").text)
    assert f"Approved from AI draft {made} by {ME}" in page
    old = client.get("/p/REFERENCE/items/AC-0044").text
    assert "A clearer version is approved:" in old and f'href="/p/REFERENCE/items/{ac}"' in old


def test_an_out_of_date_test_says_so_in_few_words_and_the_page_never_repeats_itself(client, conn):
    page = plain(client.get("/p/DEMO/items/REQ-901").text)
    assert "Last passed on 2026-12-01, before CR-901 and version 2.0" in page and "RULE_CHANGE" not in page
    meaning = client.get("/p/DEMO/items/REQ-901").text.split("What it means for")[1].split("</table>")[0]
    assert ">Requirement<" not in meaning
    assert ">Requirement<" in client.get("/p/DEMO/releases/D27.01").text
