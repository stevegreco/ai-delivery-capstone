"""W8-14: the AI quality page, and updating a release's summary from the app. Fakes only, no paid calls."""

import re
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from delivery_assurance import ai_quality, golden_runs, readiness_summary as rs
from delivery_assurance.db import get_engine
from delivery_assurance.llm import complete
from delivery_assurance.readiness import assess
from delivery_assurance.web import quality
from delivery_assurance.web.app import app
from delivery_assurance.web.core import in_project
from test_readiness_summary import GOOD, PACK, cleanup, fake_client, verdicts  # noqa: F401  (fixture)
from test_web_reviews import client, conn  # noqa: F401  (fixtures)

RELEASE = "R27.01"
URL = f"/summary/{RELEASE}"


# --- AI quality ------------------------------------------------------------------------

def test_the_page_shows_the_stored_score_and_every_question(client):  # noqa: F811
    run = golden_runs.latest_full(golden_runs.load_all())
    page = client.get("/quality").text
    assert f"<h1>{run['passed']} of {run['total']} test questions passed</h1>" in page
    assert page.count('<ds-badge variant="danger">Failed</ds-badge>') == run["failed"]
    for s in run["scenarios"]:
        assert page.count(f'id="{s["id"]}"') == 1
    passed_part = page.index('<span class="count">%d</span>Passed' % run["passed"])
    for s in run["scenarios"]:
        assert (page.index(f'id="{s["id"]}"') > passed_part) == s["passed"]      # failures come first, open
    assert run["commit"] in page and all(c["prompt_version"] in page for c in run["calls"])


def test_the_final_evaluation_reads_23_of_30_and_says_who_answered(client, monkeypatch):  # noqa: F811
    final = [r for r in golden_runs.load_all() if r["label"] == "w8-02"]
    monkeypatch.setattr(golden_runs, "load_all", lambda: final)
    page = client.get("/quality").text
    assert "<h1>23 of 30 test questions passed</h1>" in page and "December 28, 2026, for $0.15" in page
    # Thirteen questions cost something, so a model answered them; G-027 and G-029 failed.
    assert "answered 13 of the questions and passed 11" in page and "the other 17 and passed 12" in page
    assert "Search didn&#39;t find DOC-05" in page or "Search didn't find DOC-05" in page


def test_the_page_shows_the_comparison_the_jobs_and_the_gaps(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("LLM_MODEL_TEST_GENERATION", "claude-opus-5-6")
    page = client.get("/quality").text
    assert "91% right" in page and "3 of 3 usable" in page and "covers 93%" in page
    assert "The decision was Sonnet 5.6." in page                 # a setting that departs from the ADR shows
    assert "95%" in page and "0 of 30" in page and page.count("not recorded") >= 2
    assert 'href="/review/golden"' in page and 'href="/runs"' in page


def test_an_empty_call_log_is_a_page(client, conn):  # noqa: F811
    conn.execute(text("TRUNCATE llm_call CASCADE"))               # rolled back with the test
    page = client.get("/quality")
    assert page.status_code == 200 and "No AI call is logged in this database yet" in page.text


def test_nothing_saved_yet_is_a_page(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(golden_runs, "load_all", lambda: [])
    monkeypatch.setattr(ai_quality.model_eval, "load_runs", lambda: [])
    monkeypatch.setattr(ai_quality, "retrieval_recall", lambda: None)
    monkeypatch.setattr(ai_quality, "injection", lambda: None)
    page = client.get("/quality")
    assert page.status_code == 200 and "No full AI evaluation is saved yet" in page.text
    assert "No model comparison is saved" in page.text and "No search result is saved" in page.text


def test_names_in_words():
    assert quality.model_name("claude-sonnet-5-6") == "Sonnet 5.6" and quality.model_name("gpt-6-luna") == "gpt-6-luna"
    assert quality.day(None) == "not recorded"


# --- Update summary ----------------------------------------------------------------------

@pytest.fixture
def provider(monkeypatch, cleanup):  # noqa: F811
    """The real flow and database, with a small evidence pack and fake replies. Returns what was sent."""
    with get_engine().connect() as c:
        fp = rs.fingerprint(assess(c, RELEASE))
    monkeypatch.setattr(rs, "build_pack", lambda *a: replace(PACK, release=RELEASE, fingerprint=fp))
    fake, sent = fake_client(GOOD, verdicts(*[("SUPPORTED", False)] * 5))
    monkeypatch.setattr(rs, "complete", lambda *a, **k: complete(*a, **{**k, "client": fake}))
    return SimpleNamespace(sent=sent, client=fake)


@pytest.fixture
def browser():
    return TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"},
                      follow_redirects=False)


def seen(page: str) -> str:
    return re.search(r'name="seen" value="([^"]+)"', page)[1]


def test_the_release_leads_to_a_free_page_with_the_price(browser, provider, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    release = browser.get(in_project(f"/releases/{RELEASE}", "REFERENCE"), follow_redirects=True).text
    assert f'href="{URL}"' in release and "uv run readiness-summary" not in release
    page = browser.get(URL).text
    assert "claude-haiku-5-5" in page and "for about $0.00" in page and "Blocked" in page
    assert provider.sent == []


def test_a_double_post_pays_once(browser, provider):
    form = {"seen": seen(browser.get(URL).text)}
    done = browser.post(URL, data=form)
    assert done.status_code == 303 and done.headers["location"].startswith(f"{in_project(f"/releases/{RELEASE}", "REFERENCE")}?updated=")
    page = browser.get(done.headers["location"], follow_redirects=True).text
    assert 'label="Summary updated"' in page and "It cost $" in page
    assert 'label="Summary updated"' not in browser.get(in_project(f"/releases/{RELEASE}", "REFERENCE"), follow_redirects=True).text
    again = browser.post(URL, data=form)
    assert again.status_code == 409 and "Nothing was run" in again.text
    assert f"summary of {RELEASE} has changed" in again.text
    assert len(provider.sent) == 2                                # one answer and one check


def test_a_second_click_during_the_run_is_refused(browser, provider):
    form = {"seen": seen(browser.get(URL).text)}
    with rs._only_update(get_engine(), RELEASE, "REFERENCE"):
        refused = browser.post(URL, data=form)
    assert refused.status_code == 409 and "already running" in refused.text and provider.sent == []


def test_an_outdated_or_missing_token_is_refused(browser, provider):
    for form in ({"seen": "0-old"}, {}):
        refused = browser.post(URL, data=form)
        assert refused.status_code == 409 and "has changed" in refused.text
    assert provider.sent == []


def test_a_failed_call_says_what_was_spent(browser, provider):
    def broken(**kwargs):
        raise ConnectionError("no network")
    provider.client.messages.create = broken
    failed = browser.post(URL, data={"seen": seen(browser.get(URL).text)})
    assert failed.status_code == 502
    assert "no summary was saved. Nothing was spent." in failed.text and "no network" in failed.text


def test_a_withheld_summary_says_so_on_the_release(browser, provider, monkeypatch):
    fake, _ = fake_client({**GOOD, "blocking": []})
    monkeypatch.setattr(rs, "complete", lambda *a, **k: complete(*a, **{**k, "client": fake}))
    done = browser.post(URL, data={"seen": seen(browser.get(URL).text)})
    page = browser.get(done.headers["location"], follow_redirects=True).text
    assert "The new summary was withheld" in page and "is not cited" in page


def test_unknown_releases_and_other_sites(browser, provider):
    assert browser.get("/summary/R99.99").status_code == 404
    assert browser.post("/summary/R99.99", data={"seen": "0-x"}).status_code == 404
    form = {"seen": seen(browser.get(URL).text)}
    assert browser.post(URL, data=form, headers={"origin": "http://evil.test"}).status_code == 403
    assert provider.sent == []
