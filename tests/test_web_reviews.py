"""W8-05: the review pages. Every test runs in one transaction that is rolled back, so no
draft or decision made here persists. No LLM calls."""

import pytest
from fastapi.testclient import TestClient

from delivery_assurance.db import get_engine
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.web.app import app
from delivery_assurance.web.core import db
from test_review import candidate
from test_review_tests import generated


@pytest.fixture
def conn():
    with get_engine().connect() as c:
        tx = c.begin()
        ensure_review_tables(c)
        yield c
        tx.rollback()


@pytest.fixture
def client(conn):
    app.dependency_overrides[db] = lambda: conn
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_queue_lists_both_kinds_and_says_what_each_needs(client, conn):
    test, ac = generated(conn, check="FLAGGED"), candidate(conn)
    page = client.get("/review").text
    assert f'href="/review/T{test}"' in page and f'href="/review/{ac}"' in page
    only_flagged_tests = client.get("/review?type=test&check=FLAGGED&ac=AC-0092").text
    assert f'href="/review/T{test}"' in only_flagged_tests
    assert f'href="/review/{ac}"' not in only_flagged_tests
    assert "A note" in only_flagged_tests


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
