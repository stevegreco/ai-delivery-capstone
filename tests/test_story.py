"""W8-27: the release story, results recorded by hand, retired tests and the demo's criterion rule.
Everything rolls back, and nothing is recorded under a real person's name. No LLM calls."""

import re
from datetime import date, timedelta

import pytest
from sqlalchemy import inspect, text

from delivery_assurance import test_log as log
from delivery_assurance.change_impact import stale_tests
from delivery_assurance.readiness import assess
from delivery_assurance.rebuild import rebuild
from delivery_assurance.test_log import TestLogError
from delivery_assurance.web.guided.story import step_list
from test_review_tests import generated
from test_web_drafting import seen
from test_web_guided import conn, plain  # noqa: F401  (fixture)
from test_web_reviews import client  # noqa: F401  (fixture)
from test_web_reviews import conn as database  # noqa: F401  (fixture)

# ruff: noqa: F811
AT, ME = "/story/p/DEMO/D27.01", "Dana Lee"
RULE = f"{AT}/REQ-901"


@pytest.fixture(autouse=True)
def nothing_recorded(conn):
    """The demo as `rebuild-db` leaves it, whatever was recorded in this database by hand."""
    if inspect(conn).has_table("test_log"):
        conn.execute(text("DELETE FROM test_execution WHERE test_log_id IS NOT NULL"))
        conn.execute(text("UPDATE test_case SET status = 'ACTIVE' WHERE status = 'RETIRED'"))
        conn.execute(text("DELETE FROM test_log"))


def add(conn, test, action, **fields):
    if action == "RESULT":
        fields = {"outcome": "PASS", "build": "build-9002", "ran_on": date.today(), **fields}
    return log.record(conn, "DEMO", "D27.01", test, action, **{"person": ME, "note": "Checked by hand", **fields})


def rules(conn) -> set[tuple[str, str]]:
    return {(r["rule"], r["item"]) for r in assess(conn, "D27.01", "DEMO").reasons if r["impact"] != "INFO"}


def approved_test(client, conn, ac, title) -> str:
    """A draft for one criterion, approved with the app's own button. Returns the new test's ID."""
    made = generated(conn, requirement="REQ-901", source_ac=ac, title=title)
    conn.execute(text("UPDATE test_candidate SET project = 'DEMO' WHERE id = :id"), {"id": made})
    page = client.get(f"/guided/p/DEMO/D27.01/decide/T{made}").text
    done = client.post(f"/guided/p/DEMO/D27.01/decide/T{made}", data={
        "seen": seen(page), "action": "approve", "reviewer": ME, "note": "Checked against its sources"})
    assert done.status_code == 303
    return conn.execute(text("SELECT external_id FROM test_case WHERE title = :t"), {"t": title}).scalar_one()


def click(client, test, action, at=RULE, **fields):
    form = client.get(at).text.split(f'/tests/{test}"', 1)
    last = re.search(r'name="seen" value="(\d+)"', form[1])[1] if len(form) > 1 else "0"
    return client.post(f"{at}/tests/{test}", data={"seen": last, "action": action, "reviewer": ME, "note": "Because", **fields})


# --- From "not yet" to "yes", with the page's own buttons --------------------------------------

def test_the_demo_release_goes_from_not_yet_to_ready(client, conn):
    page = plain(client.get(AT).text)
    assert "Is D27.01 safe to ship? Not yet" in page and "2 tests passed, but before the rule changed" in page
    assert "2 approved criteria have no test" in page and "Decide what happens to the 2 tests" in page

    for test in ("TC-901", "TC-902"):
        done = click(client, test, "RETIRE")
        assert done.status_code == 303 and "is retired and no longer counts" in client.get(done.headers["location"]).text
    assert assess(conn, "D27.01", "DEMO").decision == "BLOCKED"        # no test at all is worse than an old one

    made = [approved_test(client, conn, "AC-902", "Day 15 is refused"), approved_test(client, conn, "AC-903", "Day 31 is refused")]
    assert rules(conn) == {("LATEST_RUN_NOT_RUN", t) for t in made}
    assert "Run 2 tests and record how they went" in client.get(RULE).text
    for test in made:
        done = click(client, test, "RESULT", outcome="PASS", build="build-9002", ran_on=date.today().isoformat())
        assert done.status_code == 303
    assert assess(conn, "D27.01", "DEMO").decision == "READY"
    end = plain(client.get(AT).text)
    assert "Is D27.01 safe to ship? Yes" in end and "Recorded by hand by Dana Lee: Because" in end


def test_every_block_says_where_it_comes_from(client, conn):
    test = approved_test(client, conn, "AC-902", "Day 15 is refused")
    waiting = generated(conn, requirement="REQ-901", source_ac="AC-903", title="Day 31 is refused")
    conn.execute(text("UPDATE test_candidate SET project = 'DEMO' WHERE id = :id"), {"id": waiting})
    page = client.get(RULE).text
    first = {}
    for section in re.findall(r'<section class="focus"[\s\S]*?</section>', page):
        name = re.search(r'aria-labelledby="([\w-]+)"', section)[1]
        first[name] = plain(re.search(r'<span class="who[^"]*">[\s\S]*?</span>', section)[0])
    assert first == {"decision": "Worked out by fixed rules", "the-rule": "From your records",
                     "old-title": "Worked out by fixed rules", "new-title": "From your records",
                     "results-title": "From your records"}
    assert "Written by AI, not in use until you approve it" in page and f"/decide/T{waiting}" in page
    assert "Written by AI, approved by Dana Lee" in page.partition(f">{test}<")[2]      # approval isn't authorship


def test_the_draft_page_labels_the_record_the_ai_text_and_the_checks(client, conn):
    made = generated(conn, requirement="REQ-901", source_ac="AC-902", title="Day 15 is refused")
    conn.execute(text("UPDATE test_candidate SET project = 'DEMO' WHERE id = :id"), {"id": made})
    page = plain(client.get(f"/guided/p/DEMO/D27.01/decide/T{made}").text)
    assert "From your records What must be true" in page and "Written by AI What the test does" in page
    assert "Checked by fixed rules" in page


# --- What may be recorded -------------------------------------------------------------------

def test_a_result_only_counts_from_the_day_it_ran(conn):
    """TC-901 last passed on Dec 1. A run from before the change, recorded today, proves nothing new."""
    add(conn, "TC-901", "RESULT", ran_on=date(2026, 12, 2))
    assert "TC-901" in {s["test"] for s in stale_tests(conn, project="DEMO")}
    add(conn, "TC-901", "RESULT")
    assert "TC-901" not in {s["test"] for s in stale_tests(conn, project="DEMO")}
    add(conn, "TC-901", "RESULT", outcome="FAIL")                      # the later of two on one day
    assert ("LATEST_RUN_FAIL", "TC-901") in rules(conn)


@pytest.mark.parametrize("fields, says", [
    (dict(person=" "), "name"), (dict(note=" "), "shows"), (dict(build=""), "build"), (dict(outcome="FINE"), "passed"),
    (dict(ran_on=None), "day"), (dict(ran_on=date.today() + timedelta(days=1)), "future")])
def test_an_incomplete_result_is_refused(conn, fields, says):
    with pytest.raises(TestLogError, match=says):
        add(conn, "TC-901", "RESULT", **fields)
    assert log.history(conn, "DEMO") == []


def test_only_an_active_test_of_the_release_in_the_demo_project(conn):
    with pytest.raises(TestLogError, match="DEMO only"):
        log.record(conn, "REFERENCE", "R26.10", "TC-0001", "RETIRE", person=ME, note="No")
    with pytest.raises(TestLogError, match="isn't a test of anything"):
        add(conn, "TC-999", "RETIRE")
    add(conn, "TC-901", "RETIRE")
    for action in ("RETIRE", "RESULT"):
        with pytest.raises(TestLogError, match="isn't an active test"):
            add(conn, "TC-901", action)


def test_a_retired_test_can_come_back_and_both_entries_stay(conn):
    add(conn, "TC-901", "RETIRE")
    assert ("STALE_TEST", "TC-901") not in rules(conn)
    add(conn, "TC-901", "KEEP")
    assert ("STALE_TEST", "TC-901") in rules(conn)                      # kept isn't proven: it needs a run
    assert [e["action"] for e in log.history(conn, "DEMO")] == ["RETIRE", "KEEP"]


def test_an_old_page_and_a_bad_form_record_nothing(client, conn):
    assert click(client, "TC-901", "RETIRE").status_code == 303
    old = client.post(f"{RULE}/tests/TC-901", data={"seen": "0", "action": "KEEP", "reviewer": ME, "note": "x"})
    assert old.status_code == 409 and "after you opened the page" in old.text
    bad = click(client, "TC-902", "RESULT", outcome="PASS", build="b", ran_on="yesterday")
    assert bad.status_code == 409 and "year-month-day" in bad.text
    assert len(log.history(conn, "DEMO")) == 1


def test_what_was_recorded_survives_a_rebuild(conn):
    add(conn, "TC-901", "RETIRE")
    add(conn, "TC-902", "RESULT")
    before = rules(conn)
    rebuild(conn)
    log.materialize(conn)                                               # twice changes nothing
    assert rules(conn) == before and ("STALE_TEST", "TC-902") not in before
    assert conn.execute(text("SELECT count(*) FROM test_execution WHERE test_log_id IS NOT NULL")).scalar_one() == 1


# --- The criterion rule ------------------------------------------------------------------------

def test_one_test_per_requirement_is_not_enough_in_the_demo(client, conn):
    assert {i for r, i in rules(conn) if r == "CRITERION_NOT_TESTED"} == {"AC-902", "AC-903"}    # AC-901 was replaced
    approved_test(client, conn, "AC-902", "Day 15 is refused")
    assert {i for r, i in rules(conn) if r == "CRITERION_NOT_TESTED"} == {"AC-903"}


@pytest.mark.parametrize("project, release", [("REFERENCE", "R26.10"), ("SET_A", "R24.11"), ("SET_B", "RC-2026.10")])
def test_the_criterion_rule_leaves_other_projects_alone(client, conn, project, release):
    assert "CRITERION_NOT_TESTED" not in {r["rule"] for r in assess(conn, release, project).reasons}
    assert "Criterion without a test" not in client.get(f"/p/{project}/releases/{release}").text


def test_stored_steps_read_as_sentences():
    assert step_list("1. Log in.; 2. Pay; then wait") == ["1. Log in.", "2. Pay; then wait."]
    assert step_list("1. Submit a refund") == ["Submit a refund."] and step_list(None) == []


# --- The front door -----------------------------------------------------------------------------

def test_the_front_door_is_the_demo_then_the_release_opened_last(client):
    assert client.get("/").headers["location"] == AT
    client.get("/story/p/REFERENCE/R26.11")
    assert client.get("/").headers["location"] == "/story/p/REFERENCE/R26.11"
    assert 'href="/story/p/REFERENCE/R26.11"' in client.get("/p/REFERENCE/releases/R26.11").text
    assert ">All records</a>" in client.get(AT).text


@pytest.mark.parametrize("project, release", [
    ("REFERENCE", "R26.10"), ("REFERENCE", "R26.11"), ("REFERENCE", "R27.01"), ("SET_A", "R24.11"),
    ("SET_B", "RC-2026.10"), ("SET_C", "Train-7"), ("SET_C", "Train-8"), ("DEMO", "D27.01")])
def test_every_release_and_rule_tells_the_rules_own_decision(client, conn, project, release):
    result = assess(conn, release, project)
    page = client.get(f"/story/p/{project}/{release}")
    answer = {"READY": "Yes", "READY_WITH_RISK": "Yes, with accepted risk"}.get(result.decision, "Not yet")
    assert page.status_code == 200 and f"safe to ship? {answer}" in plain(page.text)
    for link in re.findall(rf'href="(/story/p/{project}/[^"/]+/[^"]+)"', page.text)[:4]:
        assert client.get(link).status_code == 200, link
    if project != "DEMO":
        assert 'name="action"' not in page.text                         # nothing can be recorded there
    assert release in client.get(f"/story/p/{project}").text


def test_an_unknown_rule_or_release_is_a_404_with_a_way_back(client):
    for address in ("/story/p/NOPE", "/story/p/DEMO/R99", f"{AT}/REQ-999"):
        page = client.get(address)
        assert page.status_code == 404 and 'href="/">Back to the start' in page.text, address
