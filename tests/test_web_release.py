"""W8-29: a release on one page: what to clear, and accepting a risk where it is listed.
Everything rolls back. No LLM calls."""

import re

import pytest
from sqlalchemy import inspect, text

from delivery_assurance import risk_acceptance
from delivery_assurance.readiness import assess
from test_web_reviews import client  # noqa: F401  (fixture)
from test_web_reviews import conn as database  # noqa: F401  (fixture)

# ruff: noqa: F811
R = "/p/REFERENCE/releases/R26.10"
ME = "Dana Lee"


@pytest.fixture
def conn(database):
    """The database as `rebuild-db` leaves it: what people have reviewed and accepted since then is
    taken away inside the test's transaction, so a decision made in the app can't break a test."""
    for made in ("test_candidate", "ac_candidate"):
        database.execute(text(f"UPDATE {made} SET status = 'EVAL'"))      # no page shows these
    if inspect(database).has_table("risk_acceptance"):
        database.execute(text("DELETE FROM risk_acceptance"))
    if inspect(database).has_table("defect_log"):
        database.execute(text("""UPDATE defect SET status = source_payload ->> 'status' WHERE external_id IN
            (SELECT defect FROM defect_log) AND source_payload ? 'status'"""))
        database.execute(text("DELETE FROM defect_log"))
    for table in ("trace_link", "test_case", "acceptance_criterion"):
        database.execute(text(f"DELETE FROM {table} WHERE origin = 'AI_APPROVED'"))
    return database


def plain(html: str) -> str:
    html = re.sub(r"<(head|script)[\s\S]*?</\1>", " ", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def accept(client, rule, item, at=R, **fields):
    return client.post(f"{at}/risk/{rule}/{item}", data={"action": "accept", "reviewer": ME,
                                                         "note": "Support has a workaround", **fields})


def test_a_high_defect_can_be_accepted_and_withdrawn(client, conn):
    assert f'href="{R}/risk/OPEN_S2_DEFECT/DEF-0040"' in client.get(R).text
    form = client.get(f"{R}/risk/OPEN_S2_DEFECT/DEF-0040").text
    assert "Ship R26.10 with DEF-0040 open?" in form and "to clear</h2>" in form      # the release is still there
    done = accept(client, "OPEN_S2_DEFECT", "DEF-0040")
    assert done.status_code == 303
    page = client.get(done.headers["location"]).text
    assert "DEF-0040 no longer blocks R26.10. Recorded under Dana Lee’s name." in page and ">Withdraw <" in page
    assert accept(client, "OPEN_S2_DEFECT", "DEF-0040").status_code == 409          # a second click
    assert "Support has a workaround" in client.get(f"{R}/risk/OPEN_S2_DEFECT/DEF-0040").text
    back = accept(client, "OPEN_S2_DEFECT", "DEF-0040", action="withdraw")
    assert back.status_code == 303 and not risk_acceptance.current(conn, "R26.10", "REFERENCE")
    page = client.get(back.headers["location"]).text
    decided = plain(page[page.index('id="decided"'):])
    assert "Acceptance withdrawn" in page
    assert "Accepted the risk of DEF-0040" in decided and "Withdrew the acceptance of DEF-0040" in decided
    assert "Risk accepted" not in client.get(done.headers["location"]).text.split("<main")[1].split("to clear</h2>")[0]


@pytest.mark.parametrize("path, why", [
    (f"{R}/risk/OPEN_S1_DEFECT/DEF-0010", "it has to be fixed and closed"),
    ("/p/SET_C/releases/Train-8/risk/NO_SCOPE/Train-8", "can be accepted as a risk"),
])
def test_what_nobody_can_accept_has_no_form(client, conn, path, why):
    page = client.get(path).text
    assert "Nobody can accept" in page and why in page and '<form method="post"' not in page
    assert client.post(path, data={"action": "accept", "reviewer": ME, "note": "x"}).status_code == 409
    assert not risk_acceptance.current(conn, "R26.10", "REFERENCE")


@pytest.mark.parametrize("fields", [dict(reviewer=""), dict(note=" ")])
def test_accepting_needs_a_name_and_a_reason(client, conn, fields):
    refused = accept(client, "OPEN_S2_DEFECT", "DEF-0040", **fields)
    assert refused.status_code == 409 and "Not recorded" in refused.text
    assert (fields.get("reviewer") is None) or "Support has a workaround" in refused.text     # nothing typed is lost
    assert not risk_acceptance.current(conn, "R26.10", "REFERENCE")


def test_a_top_priority_gap_can_be_accepted_as_a_risk(client, conn):
    at = "/p/REFERENCE/releases/R26.11"
    assert f'href="{at}/risk/UNCOVERED_P0/REQ-090"' in client.get(at).text
    assert accept(client, "UNCOVERED_P0", "REQ-090", at=at).status_code == 303
    assert "UNCOVERED_P0" in {r["rule"] for r in assess(conn, "R26.11").reasons if r["impact"] == "ACCEPTED_RISK"}


def test_another_site_or_an_unknown_reason_records_nothing(client, conn):
    url = f"{R}/risk/OPEN_S2_DEFECT/DEF-0040"
    assert client.post(url, data={"reviewer": ME, "note": "x"}, headers={"origin": "https://evil.example"}).status_code == 403
    assert client.get(f"{R}/risk/OPEN_S2_DEFECT/DEF-9999").status_code == 404
    assert client.get("/p/REFERENCE/releases/R99/risk/OPEN_S2_DEFECT/DEF-0040").status_code == 404
    assert not risk_acceptance.current(conn, "R26.10", "REFERENCE")


def test_what_needs_a_look_waits_below_what_blocks(client, conn):
    result = assess(conn, "R26.10")
    blocking, review = (sum(r["impact"] == i for r in result.reasons) for i in ("BLOCKED", "REVIEW_REQUIRED"))
    page = client.get(R).text
    first, rest = page.split("Needs a look <", 1)
    assert f"{blocking} things to clear</h2>" in first and first.count('<tr class="reason"') == blocking
    assert rest.split("</details>")[0].count('<tr class="reason"') == review
