"""W8-06: drafting from the app. The paid run is replaced by a fake that saves drafts in the
test's own transaction, which is rolled back. No LLM calls."""

import re
from types import SimpleNamespace

import pytest

from delivery_assurance.web import drafting
from test_review import candidate
from test_web_reviews import client, conn  # noqa: F401  (fixtures)


@pytest.fixture
def paid(monkeypatch, conn):  # noqa: F811
    """Stands in for the paid run. Returns the list of runs that happened."""
    runs = []

    def fake(target, pack, **options):
        runs.append(target.ac)
        row = candidate(conn)
        return SimpleNamespace(draft="drafts", output_id=output_of(conn, "ac_candidate", row))
    monkeypatch.setattr(drafting, "run_one", fake)
    return runs


def output_of(conn, table, row):  # noqa: F811
    return conn.exec_driver_sql(f"SELECT grounded_output_id FROM {table} WHERE id = {row}").scalar_one()


def seen(page: str) -> str:
    return re.search(r'name="seen" value="(\d+)"', page)[1]


def test_the_preview_shows_evidence_and_cost_and_pays_nothing(client, paid):  # noqa: F811
    assert 'href="/draft/ac/AC-0044"' in client.get("/items/AC-0044").text
    page = client.get("/draft/ac/AC-0044").text
    assert "DOC-06-T1" in page and "about $0.09" in page
    assert paid == []


def test_the_preview_warns_about_the_drafts_a_run_would_replace(client, conn):  # noqa: F811
    candidate(conn)
    page = client.get("/draft/ac/AC-0044").text
    assert "Replaces 1 undecided draft." in page
    assert 'href="/review?type=ac&ac=AC-0044"' in page


def test_a_run_opens_its_drafts_and_the_same_page_cannot_pay_twice(client, paid):  # noqa: F811
    opened = seen(client.get("/draft/ac/AC-0044").text)
    done = client.post("/draft/ac/AC-0044", data={"seen": opened})
    assert done.status_code == 303
    assert "1 draft written from AC-0044" in client.get(done.headers["location"]).text
    again = client.post("/draft/ac/AC-0044", data={"seen": opened})
    assert again.status_code == 409 and "Nothing was run" in again.text
    assert paid == ["AC-0044"]


def test_a_second_run_is_refused_while_the_first_is_going(client, paid):  # noqa: F811
    opened = seen(client.get("/draft/ac/AC-0044").text)
    with drafting.only_run(drafting.KINDS["ac"], "AC-0044"):
        refused = client.post("/draft/ac/AC-0044", data={"seen": opened})
    assert refused.status_code == 409 and "already going" in refused.text
    assert paid == []
    assert client.post("/draft/ac/AC-0044", data={"seen": opened}).status_code == 303


def test_a_failed_call_is_a_page_and_can_be_tried_again(client, monkeypatch):  # noqa: F811
    def broken(*args, **options):
        raise ConnectionError("no network")
    monkeypatch.setattr(drafting, "run_one", broken)
    opened = seen(client.get("/draft/ac/AC-0044").text)
    for _ in range(2):
        failed = client.post("/draft/ac/AC-0044", data={"seen": opened})
        assert failed.status_code == 502 and "no network" in failed.text


def test_unknown_items_are_404_and_another_site_cannot_spend(client, paid):  # noqa: F811
    assert client.get("/draft/ac/AC-9999").status_code == 404
    assert client.get("/draft/poem/AC-0044").status_code == 404
    assert client.post("/draft/ac/AC-9999", data={"seen": 0}).status_code == 404
    elsewhere = client.post("/draft/ac/AC-0044", data={"seen": 0}, headers={"origin": "http://evil.test"})
    assert elsewhere.status_code == 403 and paid == []
