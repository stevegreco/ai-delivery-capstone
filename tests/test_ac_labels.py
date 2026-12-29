"""W8-02 D5, D6: saved clarity labels, and the INFO reasons readiness reads from them.
Fake LLM client only: no network, no key, no cost."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select

from delivery_assurance import ac_labels
from delivery_assurance.ac_labels import AcLabel, in_scope, label_missing, missing, unclear_criteria
from delivery_assurance.db import get_engine
from delivery_assurance.llm.usage import LlmCall, UsageBase
from delivery_assurance.readiness import assess, render
from delivery_assurance.readiness_summary import fingerprint
from delivery_assurance.web.rules import rule_results
from delivery_assurance.web.core import db

REQUEST_ID = "req_test_ac_labels"
RELEASE = "R26.11"


def client(label: str = "AMBIGUOUS"):
    reply = {"label": label, "reasons": ["The user is named.", "'fast' has no threshold."], "suggested_rewrite": "",
             "confidence": "high"}
    return SimpleNamespace(messages=SimpleNamespace(create=lambda **_: SimpleNamespace(
        model="claude-haiku-5-5", stop_reason="end_turn", stop_details=None,
        content=[SimpleNamespace(type="text", text=json.dumps(reply))],
        usage=SimpleNamespace(input_tokens=1, output_tokens=1, cache_read_input_tokens=0,
                              cache_creation_input_tokens=0), _request_id=REQUEST_ID)))


@pytest.fixture
def conn(monkeypatch):
    """Labels from this test only: its own prompt version hides any real ones."""
    monkeypatch.setattr(ac_labels, "PROMPT_VERSION", "test-labels")
    monkeypatch.setenv("LLM_MODEL_AC_CLASSIFIER", "claude-haiku-5-5")      # what client() replies as
    UsageBase.metadata.create_all(get_engine(), checkfirst=True)
    with get_engine().connect() as c:
        yield c
    with get_engine().begin() as c:
        c.execute(delete(AcLabel).where(AcLabel.prompt_version == "test-labels"))
        c.execute(delete(LlmCall).where(LlmCall.request_id == REQUEST_ID))


def test_no_label_means_not_rated_never_clear(conn):
    reasons, line, unrated = unclear_criteria(conn, RELEASE)
    assert reasons == [] and "has been rated yet" in line and unrated == len(in_scope(conn, RELEASE))
    [rule] = [r for r in rule_results(assess(conn, RELEASE)) if r["name"] == "UNCLEAR_CRITERIA"]
    assert rule["outcome"] == "NOT_RATED"


def test_an_unclear_criterion_is_a_reason_that_never_moves_the_decision(conn):
    before = assess(conn, RELEASE)
    c = in_scope(conn, RELEASE)[0]
    assert label_missing(get_engine(), [c], client=client())[:2] == (1, 0)
    after = assess(conn, RELEASE)
    [r] = [r for r in after.reasons if r["rule"] == "UNCLEAR_CRITERIA"]
    assert (r["impact"], r["item"], r["evidence"]) == ("INFO", c.requirement, [c.requirement, c.ac])
    assert c.ac in r["detail"] and "'fast' has no threshold." in r["detail"]
    assert fingerprint(after) == fingerprint(before)     # so a stored AI summary stays current
    assert after.decision == before.decision and len(after.reasons) == len(before.reasons) + 1
    assert "1 of 1 rated criteria" in after.ambiguity and "not rated yet" in after.ambiguity
    assert after.ambiguity in render(after)


def test_a_clear_label_gives_no_reason(conn):
    label_missing(get_engine(), in_scope(conn, RELEASE)[:1], client=client("TESTABLE"))
    reasons, line, _ = unclear_criteria(conn, RELEASE)
    assert reasons == [] and "0 of 1 rated" in line


def test_each_text_is_rated_once_and_a_changed_text_loses_its_label(conn):
    c, *_ = todo = missing(conn, RELEASE, "REFERENCE")
    label_missing(get_engine(), [c], client=client())
    assert len(missing(conn, RELEASE, "REFERENCE")) == len(todo) - 1
    assert replace(c, ac_text=c.ac_text + " Changed.").input_hash not in ac_labels.saved(conn, [c.input_hash])


def test_another_models_label_is_not_reused(conn, monkeypatch):
    c = in_scope(conn, RELEASE)[0]
    label_missing(get_engine(), [c], client=client())
    assert c.input_hash in ac_labels.saved(conn, [c.input_hash])
    monkeypatch.setenv("LLM_MODEL_AC_CLASSIFIER", "claude-sonnet-5-6")
    assert ac_labels.saved(conn, [c.input_hash]) == {}


def test_a_malformed_reply_saves_nothing(conn):
    c = in_scope(conn, RELEASE)[0]
    assert label_missing(get_engine(), [c], client=client("MAYBE"))[:2] == (0, 1)
    assert not conn.execute(select(AcLabel.id).where(AcLabel.prompt_version == "test-labels")).all()


def test_the_app_lists_unclear_requirements_and_their_page_opens(conn):
    from fastapi.testclient import TestClient

    from delivery_assurance.web.app import app
    c = in_scope(conn, RELEASE)[0]
    label_missing(get_engine(), [c], client=client())
    app.dependency_overrides[db] = lambda: conn
    try:
        browser = TestClient(app, base_url="http://localhost")
        page = browser.get(f"/p/REFERENCE/releases/{RELEASE}").text
        section = page[page.index("Unclear requirements"):]
        assert c.ac in section[:section.index("</details>")]
        assert "has no threshold" not in section          # the list stays short
        assert "&#39;fast&#39; has no threshold." in browser.get(f"/p/REFERENCE/items/{c.requirement}").text
    finally:
        app.dependency_overrides.pop(db)


def test_with_every_criterion_rated_clear_the_rule_passes(conn):
    label_missing(get_engine(), missing(conn, RELEASE, "REFERENCE"), client=client("TESTABLE"))
    result = assess(conn, RELEASE)
    [rule] = [r for r in rule_results(result) if r["name"] == "UNCLEAR_CRITERIA"]
    assert result.unrated == 0 and rule["outcome"] == "PASS"
