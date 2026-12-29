"""W8-17: the Guided view. It must show the same facts as Records and keep every guard, so these
tests press its buttons and compare it with the shared functions. Everything rolls back, except the
runs started with `live`, which clean up after themselves. No LLM calls."""

import re
from types import SimpleNamespace

import pytest
from sqlalchemy import insert, inspect, text

from delivery_assurance import ac_labels, risk_acceptance
from delivery_assurance import drafting_runs as runs
from delivery_assurance.llm import model_for
from delivery_assurance.llm.usage import UsageBase
from delivery_assurance.llm.usage import record as record_call
from delivery_assurance.readiness import assess
from delivery_assurance.web.guided.next_steps import CHECK_TEST, DRAFT_TEST, REWRITE, find_work, path_of
from delivery_assurance.web.guided.shell import in_words
from delivery_assurance.web.guided.work import questions
from delivery_assurance.web.nav import guided_href
from test_drafting_runs import SUPPORTED, engine, model  # noqa: F401  (fixtures)
from test_review import candidate
from test_review_tests import generated
from test_test_generation import make
from test_web_drafting import live, seen  # noqa: F401  (fixture)
from test_web_reviews import client  # noqa: F401  (fixture)
from test_web_reviews import conn as database  # noqa: F401  (fixture)

# ruff: noqa: F811
AT = "/guided/p/REFERENCE/R26.10"
ME = "Dana Lee"


@pytest.fixture
def conn(database):
    """The database as `rebuild-db` leaves it: what people have reviewed and accepted since then is
    taken away inside the test's transaction, so a decision made in the app can't break a test."""
    for made in ("test_candidate", "ac_candidate"):
        database.execute(text(f"UPDATE {made} SET status = 'EVAL'"))      # no page shows these
    if inspect(database).has_table("risk_acceptance"):
        database.execute(text("DELETE FROM risk_acceptance"))
    for table in ("trace_link", "test_case", "acceptance_criterion"):
        database.execute(text(f"DELETE FROM {table} WHERE origin = 'AI_APPROVED'"))
    return database


def plain(html: str) -> str:
    html = re.sub(r"<(head|script)[\s\S]*?</\1>", " ", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def decide(client, ref, action="approve", at=AT, **fields):
    page = client.get(f"{at}/decide/{ref}").text
    return client.post(f"{at}/decide/{ref}", data={
        "seen": seen(page), "action": action, "reviewer": ME, "note": "Checked against its sources", **fields})


def all_but(conn, requirement: str) -> dict:
    """The query that skips every other step on R26.10, whatever this database has cleared already."""
    blocking = find_work(conn, assess(conn, "R26.10", "REFERENCE"), "REFERENCE").blocking
    assert requirement in {s.requirement for s in blocking}
    return {"skip": ",".join(s.requirement for s in blocking if s.requirement != requirement)}


@pytest.fixture
def rated(conn, monkeypatch):
    """rated("AC-0203", "TESTABLE") saves one label. Real ones are hidden, and a fresh database has none."""
    monkeypatch.setattr(ac_labels, "PROMPT_VERSION", "test-labels")
    UsageBase.metadata.create_all(conn, checkfirst=True)

    def rate(ac: str, label: str) -> None:
        found = next(c for c in ac_labels.in_scope(conn, "R26.10") if c.ac == ac)
        call = record_call(conn, provider="fake", model=model_for(ac_labels.TASK), prompt_version="test-labels",
                           prompt_hash="0" * 64, input_tokens=0, output_tokens=0, cache_read_tokens=0,
                           cache_write_tokens=0, latency_ms=0)
        conn.execute(insert(ac_labels.AcLabel).values(
            input_hash=found.input_hash, prompt_version="test-labels", label=label, reasons=[], llm_call_id=call))
    return rate


# --- Now: fixed rules pick the next thing ---------------------------------------------

def test_work_is_sorted_by_who_can_do_it_and_nothing_is_lost(conn):
    generated(conn, requirement="REQ-059", source_ac="AC-0185")
    result = assess(conn, "R26.10", "REFERENCE")
    work = find_work(conn, result, "REFERENCE")
    blocking = [r for r in result.reasons if r["impact"] == "BLOCKED"]
    assert work.blocked == len(blocking) == len(work.blocking) + len(work.teams)
    kinds = {s.requirement: s.kind for s in work.blocking}
    assert kinds["REQ-059"] == CHECK_TEST and kinds["REQ-072"] == DRAFT_TEST and kinds["REQ-065"] == REWRITE
    assert [s.kind for s in work.blocking] == sorted((s.kind for s in work.blocking),
                                                     key=(CHECK_TEST, "CHECK_AC", DRAFT_TEST, REWRITE).index)
    assert {r["rule"] for r, _ in work.teams} == {"OPEN_S1_DEFECT", "OPEN_S2_DEFECT"}


def test_now_shows_one_step_and_skip_shows_the_next(client, conn):
    generated(conn, requirement="REQ-059", source_ac="AC-0185", title="A wrong role is refused")
    first = client.get(AT).text
    assert first.count("no active test</h2>") == 1 and "R26.10 can’t ship yet" in first
    skip = re.search(r'\?skip=([^"]+)"', first)[1]
    second = client.get(AT, params={"skip": skip}).text
    assert re.search(r'id mut">(REQ-\d+)', first)[1] != re.search(r'id mut">(REQ-\d+)', second)[1]
    everything = ",".join(s.requirement for s in find_work(conn, assess(conn, "R26.10", "REFERENCE"), "REFERENCE").blocking)
    assert client.get(AT, params={"skip": everything}).text.count("no active test</h2>") == 1   # starts again


def test_a_paid_step_names_its_price_and_a_visit_pays_nothing(client, conn, model, rated):
    rated("AC-0203", "AMBIGUOUS")
    html = client.get(AT, params=all_but(conn, "REQ-065")).text
    page = plain(html)
    assert "Rate-limit failed login has no active test" in page and "None of its three criteria is approved" in page
    assert "Have AI rewrite it, about $0.03" in html and f'action="{AT}/draft/ac/AC-0203"' in html
    assert client.get(f"{AT}/draft/test/AC-0185").status_code == 200
    assert "AI can’t draft tests from it yet" in client.get(f"{AT}/draft/test/AC-0203").text
    assert model.sent == 0


def test_a_project_without_drafting_says_so_and_offers_no_paid_step(client):
    page = client.get("/guided/p/SET_A/R24.11").text
    assert "/draft/" not in page and "AI drafting works on the Reference and Demo projects only" in page
    assert client.get("/guided/p/SET_A/R24.11/decide/T1").status_code == 404
    assert client.get("/guided/p/SET_A/R24.11/draft/test/AC-0185").status_code == 404


# --- Decide -------------------------------------------------------------------------------

def test_approving_a_test_clears_the_gap_and_says_so(client, conn):
    ref = f"T{generated(conn, requirement='REQ-059', source_ac='AC-0185', questions=['Is REQ-059 the right one?'])}"
    page = client.get(f"{AT}/decide/{ref}").text
    assert "Would passing this test prove the criterion?" in page and "stops blocking R26.10" in page
    before = find_work(conn, assess(conn, "R26.10", "REFERENCE"), "REFERENCE").blocked
    done = decide(client, ref)
    assert done.status_code == 303 and done.headers["location"].startswith("/story/p/REFERENCE/R26.10/REQ-059?recorded=")
    after = client.get(done.headers["location"]).text
    assert "Approved, under Dana Lee’s name." in after
    assert find_work(conn, assess(conn, "R26.10", "REFERENCE"), "REFERENCE").blocked == before - 1
    assert "REQ-059" not in re.findall(r'id mut">(REQ-\d+)', client.get(AT).text)


def test_a_rewrite_shows_old_and_new_wording_and_an_approval_adds_a_criterion(client, conn):
    ref = candidate(conn)
    page = plain(client.get(f"{AT}/decide/{ref}").text)
    assert "Old wording" in page and "New wording" in page and "Is this what the system should do?" in page
    done = client.get(decide(client, ref).headers["location"]).text
    assert "an approved criterion, so a test can be drafted from it" in done


@pytest.mark.parametrize("made, fields, reason", [
    (dict(), dict(reviewer=" "), "name"),
    (dict(questions=["Which code?"]), dict(note=""), "question"),
    (dict(expected_result="returns <code>"), dict(), "placeholder"),
    (dict(), dict(action="reject", note=""), "reason"),
    (dict(), dict(seen="999999"), "after you opened it")])
def test_a_refused_decision_writes_nothing_and_keeps_the_note(client, conn, made, fields, reason):
    ref = f"T{generated(conn, **made)}"
    count = "SELECT count(*) FROM review_decision"
    before = conn.execute(text(count)).scalar_one()
    refused = decide(client, ref, **{"note": "my own words"} | fields)
    alert = plain(re.search(r"<ds-alert[\s\S]*?</ds-alert>", refused.text)[0]).lower()
    assert refused.status_code == 409 and "not recorded" in refused.text.lower() and reason in alert, alert
    assert conn.execute(text(count)).scalar_one() == before
    if fields.get("note") != "" and not made.get("expected_result"):
        assert "my own words" in refused.text


def test_a_second_click_and_another_site_record_nothing_more(client, conn):
    ref = f"T{generated(conn)}"
    form = {"seen": seen(client.get(f"{AT}/decide/{ref}").text), "action": "approve", "reviewer": ME, "note": "ok"}
    assert client.post(f"{AT}/decide/{ref}", data=form, headers={"origin": "http://evil.test"}).status_code == 403
    assert client.post(f"{AT}/decide/{ref}", data=form).status_code == 303
    assert client.post(f"{AT}/decide/{ref}", data=form).status_code == 409
    closed = client.get(f"{AT}/decide/{ref}").text
    assert "This one is already approved" in closed and 'id="decide"' not in closed


def test_a_broken_draft_can_be_changed_then_approved(client, conn):
    ref = f"T{generated(conn, expected_result='returns <code>')}"
    page = client.get(f"{AT}/decide/{ref}").text
    assert "It can’t be approved yet" in page and 'value="approve"' not in page
    form = client.get(f"{AT}/decide/{ref}?editing=1").text
    saved = client.post(f"{AT}/decide/{ref}/edit", data={
        "seen": seen(form), "reviewer": ME, "note": "", "title": "Replay creates no second charge",
        "preconditions": "an authorized payment exists", "steps": "Submit the request\nSubmit it again",
        "expected_result": "the existing payment is returned"})
    assert saved.status_code == 303 and saved.headers["location"].startswith(f"{AT}/decide/{ref}?recorded=")
    after = client.get(saved.headers["location"]).text
    assert "Your change is saved." in after and "Written by AI, changed by a person" in after
    assert decide(client, ref).status_code == 303


def test_an_older_draft_says_there_is_a_newer_one(client, conn):
    old, new = generated(conn), generated(conn)
    assert "There is a newer draft" in client.get(f"{AT}/decide/T{old}").text
    assert "There is a newer draft" not in client.get(f"{AT}/decide/T{new}").text


def test_questions_that_name_a_record_come_first():
    asked = ["Which load?", "Is 500 ms right after CR-027?", "How long?", "Does this AC belong to REQ-021?"]
    assert questions(asked) == ([asked[1], asked[3]], [asked[0], asked[2]])
    assert questions(["a", "b", "c"]) == (["a", "b"], ["c"]) and questions([]) == ([], [])


# --- Paying for drafts ---------------------------------------------------------------------

def test_one_click_is_one_run_and_leads_to_the_first_draft(live, model):
    url = f"{AT}/draft/ac/AC-0044"
    page = live.get(url).text
    assert "about $0.03" in page
    started = live.post(url, data={"seen": seen(page)})
    assert started.status_code == 303 and started.headers["location"].startswith(f"{AT}/runs/")
    runs.wait_for_runs()
    done = live.get(started.headers["location"] + "/live").text
    assert 'data-state="DONE"' in done and re.search(rf'data-next="{AT}/decide/\d+"', done)
    again = live.post(url, data={"seen": seen(page)})        # the old page can't pay twice
    assert again.status_code == 409 and "Nothing was run" in again.text and model.sent == 3


def test_a_failed_run_says_so_and_offers_a_new_price(live, model):
    model.queue = [ConnectionError("no network")]
    url = f"{AT}/draft/ac/AC-0044"
    address = live.post(url, data={"seen": seen(live.get(url).text)}).headers["location"]
    runs.wait_for_runs()
    page = live.get(address).text
    assert 'data-state="FAILED"' in page and f'href="{url}"' in page and "draft_run.js" not in page


# --- The demo project: the §26 scenario, in the app (W8-21) ----------------------------------

DEMO = "/guided/p/DEMO/D27.01"


def demo_draft(conn, **changes) -> str:
    made = generated(conn, requirement="REQ-901", source_ac="AC-902", title="Day 15 is refused", **changes)
    conn.execute(text("UPDATE test_candidate SET project = 'DEMO' WHERE id = :id"), {"id": made})
    return f"T{made}"


def test_the_changed_rule_leads_to_drafting_on_the_demo_project(live, model):
    url = f"{DEMO}/draft/test/AC-902"
    assert f'href="{url}"' in live.get(f"{DEMO}/changes/CR-901").text
    page = live.get(url)
    assert page.status_code == 200 and 'href="/p/DEMO/items/AC-902">All records</a>' in page.text and model.sent == 0
    model.queue = [{"tests": [make(title="A blank <value>")], "open_questions": []}, SUPPORTED]
    started = live.post(url, data={"seen": seen(page.text)})
    assert started.status_code == 303 and started.headers["location"].startswith(f"{DEMO}/runs/")
    runs.wait_for_runs()
    done = live.get(started.headers["location"] + "/live").text
    ref = re.search(rf'data-next="{DEMO}/decide/(T\d+)"', done)[1]
    assert f"{DEMO}/decide/{ref}" in live.get(f"{DEMO}/changes/CR-901").text
    run = started.headers["location"].rpartition("/")[2]
    assert live.get(f"{AT}/runs/{run}").status_code == 404          # not the reference project's run


def test_a_demo_draft_is_decided_in_the_app_and_never_in_the_reference_project(client, conn):
    ref, other = demo_draft(conn), demo_draft(conn)
    conn.execute(text("""UPDATE test_candidate SET position = 2, grounded_output_id =
        (SELECT grounded_output_id FROM test_candidate WHERE id = :first) WHERE id = :id"""),
        {"first": int(ref[1:]), "id": int(other[1:])})      # two drafts of one run
    assert "wait for you" in client.get(DEMO).text
    assert client.get(f"{AT}/decide/{ref}").status_code == client.get(f"/review/{ref}").status_code == 404
    done = decide(client, ref, at=DEMO)
    assert done.status_code == 303 and done.headers["location"].startswith("/story/p/DEMO/D27.01/REQ-901?recorded=")
    after = client.get(done.headers["location"]).text
    assert "Approved, under Dana Lee’s name." in after and f"{DEMO}/decide/{other}" in after
    assert conn.execute(text("""
        SELECT p.key FROM test_case t JOIN project p ON p.id = t.project_id
        WHERE t.title = 'Day 15 is refused'""")).scalars().all() == ["DEMO"]


# --- Accepted risk, and the end states -------------------------------------------------------

def accept(client, rule, item, at=AT, **fields):
    return client.post(f"{at}/risk/{rule}/{item}", data={"action": "accept", "reviewer": ME,
                                                         "note": "Support has a workaround", **fields})


def test_a_high_defect_can_be_accepted_and_withdrawn(client, conn):
    assert f'href="{AT}/risk/OPEN_S2_DEFECT/DEF-0040"' in client.get(AT).text
    done = accept(client, "OPEN_S2_DEFECT", "DEF-0040")
    assert done.status_code == 303
    assert "Risk accepted, under Dana Lee’s name." in client.get(done.headers["location"]).text
    assert accept(client, "OPEN_S2_DEFECT", "DEF-0040").status_code == 409          # a second click
    page = client.get(f"{AT}/risk/OPEN_S2_DEFECT/DEF-0040").text
    assert "Support has a workaround" in page and "Withdraw it" in page
    assert accept(client, "OPEN_S2_DEFECT", "DEF-0040", action="withdraw").status_code == 303
    assert not risk_acceptance.current(conn, "R26.10", "REFERENCE")
    told = plain(client.get(f"{AT}/decisions").text)
    assert "Accepted a risk" in told and "Withdrew an accepted risk" in told and "DEF-0040" in told


def test_a_critical_defect_can_never_be_accepted(client, conn):
    page = client.get(f"{AT}/risk/OPEN_S1_DEFECT/DEF-0010").text
    assert "Nobody can accept this one" in page and "<form method=\"post\"" not in page
    assert accept(client, "OPEN_S1_DEFECT", "DEF-0010").status_code in (404, 409)
    assert not risk_acceptance.current(conn, "R26.10", "REFERENCE")


@pytest.mark.parametrize("fields", [dict(reviewer=""), dict(note=" ")])
def test_accepting_needs_a_name_and_a_reason(client, conn, fields):
    assert accept(client, "OPEN_S2_DEFECT", "DEF-0040", **fields).status_code == 409
    assert not risk_acceptance.current(conn, "R26.10", "REFERENCE")


def test_a_release_goes_from_blocked_to_its_end_state(client, conn):
    """R27.01, by its own buttons: approve what is drafted for its gap, accept its S2 defects."""
    at = "/guided/p/REFERENCE/R27.01"
    work = find_work(conn, assess(conn, "R27.01", "REFERENCE"), "REFERENCE")
    for step in work.blocking:
        ref = f"T{generated(conn, requirement=step.requirement, source_ac=step.ac or step.drafts[0].state.source_ac)}"
        assert decide(client, ref, at=at).status_code == 303
    assert "The rest is with the teams" in client.get(at).text
    for reason, _ in work.teams:
        assert accept(client, reason["rule"], reason["item"], at=at).status_code == 303
    end, records = client.get(at).text, client.get("/p/REFERENCE/releases/R27.01").text
    result = assess(conn, "R27.01", "REFERENCE")
    assert result.decision == "REVIEW_REQUIRED" and "Nothing blocks R27.01, but it needs a look" in end
    assert "can't ship yet" not in records
    # Take away what needs a look: what is left is a release that can ship with its accepted risks.
    for decision, says in (("READY_WITH_RISK", "R27.01 can ship, with accepted risks"), ("READY", "R27.01 can ship<")):
        kept = [r for r in result.reasons if decision == "READY_WITH_RISK" and r["impact"] == "ACCEPTED_RISK"]
        assert says in ended(client, at, result, decision, kept)


def ended(client, at, result, decision, reasons):
    from dataclasses import replace
    from delivery_assurance.web.guided import work
    done = replace(result, decision=decision, reasons=reasons)
    before, work.release_or_404 = work.release_or_404, lambda *_: done
    try:
        return client.get(at).text
    finally:
        work.release_or_404 = before


# --- Both views, side by side -------------------------------------------------------------------

def test_the_switch_leads_to_the_same_thing_in_the_other_view(client, conn):
    ref = f"T{generated(conn)}"
    client.cookies.set("release-REFERENCE", "R26.10")
    assert f'href="{AT}/decide/{ref}">Guided</a>' in client.get(f"/review/{ref}").text
    assert f'href="/review/{ref}">All records</a>' in client.get(f"{AT}/decide/{ref}").text
    assert f'href="{AT}">Guided</a>' in client.get("/p/REFERENCE/releases/R26.10").text
    assert 'href="/p/REFERENCE/releases/R26.10">All records</a>' in client.get(AT).text
    assert guided_href("/p/SET_C/releases", "SET_C", "") == "/guided/p/SET_C"


@pytest.mark.parametrize("project, release", [
    ("REFERENCE", "R26.10"), ("REFERENCE", "R26.11"), ("REFERENCE", "R27.01"), ("SET_A", "R24.11"),
    ("SET_B", "RC-2026.10"), ("SET_C", "Train-7"), ("DEMO", "D27.01")])
def test_every_release_shows_the_same_decision_and_count(client, conn, project, release):
    result = assess(conn, release, project)
    page = plain(client.get(f"/guided/p/{project}/{release}").text)
    work = find_work(conn, result, project)
    assert {"BLOCKED": "can’t ship yet", "REVIEW_REQUIRED": "it needs a look"}[result.decision] in page
    blocked = [r for r in result.reasons if r["impact"] == "BLOCKED"]        # the rules' own count
    if blocked:
        assert re.search(r"(\w+) things? blocks? it", page)[1].lower() == in_words(len(blocked))
    if work.blocking:
        assert f"{len(work.blocking)} you can clear" in page
    look = sum(r["impact"] == "REVIEW_REQUIRED" for r in result.reasons)
    if look and (work.blocking or not work.mine):
        assert re.search(rf"\b{look} (more )?things? to look at", page)
    assert client.get(f"/guided/p/{project}/{release}/decisions").status_code == 200
    assert release in client.get(f"/guided/p/{project}").text


def test_the_front_door_opens_the_last_release(client):
    assert client.get("/guided").headers["location"] == "/guided/p/REFERENCE"
    client.get(AT)
    assert client.get("/guided").headers["location"] == AT


def test_errors_stay_in_the_guided_view(client):
    for address in ("/guided/p/NOPE", "/guided/p/REFERENCE/R99", f"{AT}/decide/T999999", f"{AT}/runs/0",
                    f"{AT}/risk/OPEN_S2_DEFECT/DEF-9999"):
        page = client.get(address)
        assert page.status_code == 404 and 'href="/">Back to the start' in page.text, address


# --- The plan, and stopping a run -----------------------------------------------------------------

def test_the_plan_lists_every_step_its_owner_and_its_price(client, conn, model):
    generated(conn, requirement="REQ-059", source_ac="AC-0185")
    page = client.get(f"{AT}/plan").text
    work = find_work(conn, assess(conn, "R26.10", "REFERENCE"), "REFERENCE")
    steps = {"CHECK_TEST": 1, "DRAFT_TEST": 2, "CHECK_AC": 3, "REWRITE": 4}
    assert page.count('<span class="who') - page.count('<span class="who">Teams') - 2 == sum(   # 2: the release's chip and the page's label
        steps[s.kind] for s in work.blocking)
    assert all(f'id="plan-{s.requirement}"' in page for s in work.blocking)
    assert page.count('variant="primary"') == 1 and "Five things that no draft can clear" in page
    assert model.sent == 0
    assert "There’s nothing to plan here" in client.get("/guided/p/DEMO/D27.01/plan").text


def test_the_plan_moves_on_when_a_step_is_done(client, conn):
    ref = f"T{generated(conn, requirement='REQ-059', source_ac='AC-0185', title='A wrong role is refused')}"
    assert f'href="{AT}/decide/{ref}"' in client.get(f"{AT}/plan").text
    decide(client, ref)
    page = client.get(f"{AT}/plan").text
    assert 'id="plan-REQ-059"' not in page and "A wrong role is refused" in page.split("Already cleared")[1]


def test_stop_ends_a_run_before_its_next_paid_step(live, model):
    model.gate.clear()
    url = f"{AT}/draft/ac/AC-0044"
    address = live.post(url, data={"seen": seen(live.get(url).text)}).headers["location"]
    assert model.asked.wait(10)
    assert f'action="{address}/stop"' in live.get(address).text
    for _ in range(2):                                        # a second click changes nothing
        assert live.post(f"{address}/stop").headers["location"] == address
    page = live.get(f"{address}/live").text
    assert "It stops before the next paid step." in page and "/stop" not in page
    model.gate.set()
    runs.wait_for_runs()
    page = plain(live.get(address).text)
    assert "The run was stopped" in page and "no drafts were saved" in page and model.sent == 1
    records = live.get(address.replace(AT, "/draft"))
    assert "The run was stopped" in records.text
    model.queue = ["left over"]                               # stopping what has ended does nothing
    assert live.post(f"{address}/stop").status_code == 303 and model.sent == 1
    assert live.post(f"{address}/stop", headers={"origin": "http://evil.test"}).status_code == 403


def test_stop_comes_too_late_for_the_last_paid_step(live, model):
    url = f"{AT}/draft/ac/AC-0044"
    address = live.post(url, data={"seen": seen(live.get(url).text)}).headers["location"]
    runs.wait_for_runs()
    live.post(f"{address}/stop")
    assert 'data-state="DONE"' in live.get(address).text and model.sent == 3
    assert "None of its drafts waits" not in live.get(address).text


def test_stop_during_the_last_paid_step_says_it_is_too_late(live, model, engine):
    pages, answer = [], model.messages.create

    def create(**request):
        if model.sent == 2:                                   # the third call is the last one paid for
            with engine.begin() as conn:
                run = runs.runs_going(conn, "REFERENCE")[0]["id"]
            live.post(f"{AT}/runs/{run}/stop")
            pages.append(live.get(f"{AT}/runs/{run}/live").text)
        return answer(**request)

    model.messages.create = create
    url = f"{AT}/draft/ac/AC-0044"
    address = live.post(url, data={"seen": seen(live.get(url).text)}).headers["location"]
    runs.wait_for_runs()
    assert "already started its last paid step" in pages[0] and "It stops before" not in pages[0]
    assert 'data-state="DONE"' in live.get(address).text


def test_a_failure_after_a_stop_is_called_a_failure(live, model):
    model.gate.clear()
    model.queue = [ConnectionError("no network")]
    url = f"{AT}/draft/ac/AC-0044"
    address = live.post(url, data={"seen": seen(live.get(url).text)}).headers["location"]
    assert model.asked.wait(10)
    live.post(f"{address}/stop")
    model.gate.set()
    runs.wait_for_runs()
    for page in (live.get(address).text, live.get(address.replace(AT, "/draft")).text):
        assert "The run failed at step" in page and "The run was stopped" not in page


def test_a_finished_run_counts_only_the_drafts_that_still_wait(live, model, engine):
    url = f"{AT}/draft/ac/AC-0044"
    address = live.post(url, data={"seen": seen(live.get(url).text)}).headers["location"]
    runs.wait_for_runs()
    assert "ready for you" in live.get(address).text
    with engine.begin() as conn:
        conn.execute(text("""UPDATE ac_candidate SET status = 'REJECTED' WHERE grounded_output_id =
            (SELECT output_id FROM drafting_run WHERE id = :id)"""), {"id": int(address.rpartition("/")[2])})
    page = live.get(address).text
    assert "None of its drafts waits for you" in page and "ready for you" not in page


# --- What the records support, and no more ----------------------------------------------

def test_a_gap_that_does_not_block_is_still_counted_and_named(client, conn):
    conn.execute(text("UPDATE requirement SET priority = 'P1' WHERE external_id = 'REQ-072'"))
    conn.execute(text("""UPDATE release_scope SET release_blocking = FALSE
        WHERE requirement_id = (SELECT id FROM requirement WHERE external_id = 'REQ-072')"""))
    result = assess(conn, "R26.10", "REFERENCE")
    assert "UNCOVERED_P1" in {r["rule"] for r in result.reasons if r["requirement"] == "REQ-072"}
    look = sum(r["impact"] == "REVIEW_REQUIRED" for r in result.reasons)
    page = client.get(AT).text
    assert f"{look} more things to look at" in plain(page) and 'href="/p/REFERENCE/items/REQ-072"' in page
    assert "One more requirement has no active test, but it doesn’t block R26.10: REQ-072" in plain(
        client.get(f"{AT}/plan").text)


def test_a_top_priority_gap_can_be_accepted_as_a_risk(client, conn):
    at, risk = "/guided/p/REFERENCE/R26.11", "/guided/p/REFERENCE/R26.11/risk/UNCOVERED_P0/REQ-090"
    assert f'href="{risk}"' in client.get(f"{at}/plan").text
    ref = f"T{generated(conn, requirement='REQ-090', source_ac='AC-0278')}"
    assert "stops blocking R26.11" in client.get(f"{at}/decide/{ref}").text
    assert client.post(risk, data={"note": "Checked by hand", "reviewer": ME}).status_code == 303
    assert "stops blocking R26.11" not in client.get(f"{at}/decide/{ref}").text       # it no longer blocks
    page = client.get(risk).text
    assert "It has no active test" in page and "to review</h2>" not in page


def test_only_a_rated_criterion_is_called_the_clearest(client, conn, rated):
    skip = all_but(conn, "REQ-065")
    rated("AC-0202", "AMBIGUOUS")
    rated("AC-0203", "INCOMPLETE")
    page = client.get(AT, params=skip).text
    assert "start with the clearest" in page and f'action="{AT}/draft/ac/AC-0202"' in page
    conn.execute(text("DELETE FROM ac_label"))
    assert "start with this one" in client.get(AT, params=skip).text
    assert "the clearest" not in client.get(f"{AT}/plan").text


def test_drafts_that_nobody_can_approve_add_a_paid_step_to_the_plan(conn):
    generated(conn, requirement="REQ-059", source_ac="AC-0185")
    step = next(s for s in find_work(conn, assess(conn, "R26.10", "REFERENCE"), "REFERENCE").blocking
                if s.requirement == "REQ-059")
    assert [p.who for p in path_of(step)] == ["You"]
    step.drafts = [SimpleNamespace(verdict="reject")]
    path = path_of(step)
    assert [p.who for p in path] == ["You", "AI", "You"] and path[0].what.startswith("Reject") and path[1].cost


def test_a_release_with_no_scope_never_says_none(client):
    page = plain(client.get("/guided/p/SET_C/Train-8/risk/NO_SCOPE/Train-8").text)
    assert "None" not in page and "Nobody can accept this one" in page
    assert "run or check these" not in client.get("/guided/p/SET_C/Train-8").text


def test_a_run_under_an_unknown_release_is_a_404_and_cannot_be_stopped(live, model, engine):
    model.gate.clear()
    url = f"{AT}/draft/ac/AC-0044"
    address = live.post(url, data={"seen": seen(live.get(url).text)}).headers["location"]
    assert model.asked.wait(10)
    wrong = address.replace("R26.10", "R99")
    assert live.get(f"{wrong}/live").status_code == 404 and live.post(f"{wrong}/stop").status_code == 404
    with engine.begin() as conn:
        run = runs.read_run(conn, int(address.rpartition("/")[2]))
    assert run["can_stop"] and not run["stopping"]           # nothing was recorded


def test_a_gap_that_can_be_accepted_names_its_owner(client, conn):
    conn.execute(text("UPDATE requirement SET owner = 'Orders Team' WHERE external_id = 'REQ-090'"))
    page = client.get("/guided/p/REFERENCE/R26.11/risk/UNCOVERED_P0/REQ-090").text
    assert "Orders Team has it." in page


def test_a_blank_in_the_title_alone_is_explained(client, conn):
    ref = f"T{generated(conn, title='Refund within <days> is accepted')}"
    page = client.get(f"{AT}/decide/{ref}").text
    assert "The marked words are blanks." in page
    assert "The marked words" not in client.get(f"{AT}/decide/T{generated(conn)}").text
