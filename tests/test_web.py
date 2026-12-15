"""W8-01: smoke tests for the reviewer view. Each route renders against the reference data."""

from fastapi.testclient import TestClient

from delivery_assurance.readiness import assess
from delivery_assurance.web.app import RULE_TEXT, app
from delivery_assurance.web.core import engine, taproot_url

client = TestClient(app, base_url="http://localhost")   # the app answers only to its own address


def test_home_renders():
    response = client.get("/")
    assert response.status_code == 200
    assert "<h1>Releases</h1>" in response.text


def test_design_system_assets_are_served():
    home = client.get("/").text
    for path in (f"{taproot_url('tokens')}/dist/css/tokens.css",
                 f"{taproot_url('web-components')}/src/index.js"):
        assert path in home and client.get(path).status_code == 200
    assert client.get("/static/app/app.css").status_code == 200


def test_home_lists_each_release_with_its_decision():
    text = client.get("/").text
    for release in ("R26.10", "R26.11", "R27.01"):
        assert f'href="/releases/{release}"' in text
    assert "BLOCKED" in text


def test_readiness_links_blocked_reason_to_its_defect():
    # W8-01 done-when: BLOCKED -> the exact defect in two clicks (G-007: DEF-0010 blocks R26.10).
    text = client.get("/releases/R26.10").text
    assert "OPEN_S1_DEFECT" in text
    assert 'href="/items/DEF-0010"' in text


def test_unknown_release_is_404():
    assert client.get("/releases/R99.99").status_code == 404


def test_coverage_page_shows_priorities_and_gaps():
    text = client.get("/releases/R26.10/coverage").text
    assert "Coverage by priority" in text
    assert 'href="/items/REQ-005"' in text  # release-blocking P1 with no active test


def test_defect_page_traces_up_to_requirement():
    text = client.get("/items/DEF-0010").text
    assert 'href="/items/TC-0014"' in text
    assert 'href="/items/REQ-009"' in text
    assert "defects.csv" in text  # the record cites its source row


def test_every_kind_of_item_renders():
    for item in ("REQ-009", "AC-0009", "TC-0014", "EX-00001", "TR-00001"):
        assert client.get(f"/items/{item}").status_code == 200, item


def test_unknown_item_is_404():
    assert client.get("/items/REQ-999").status_code == 404
    assert client.get("/items/NOPE-1").status_code == 404


def test_errors_are_pages_with_a_way_back():
    response = client.get("/items/NOPE-1")
    assert response.headers["content-type"].startswith("text/html")
    assert "unknown item NOPE-1" in response.text
    assert "Back to releases" in response.text


def test_ac_page_links_its_tests():
    assert 'href="/items/TC-0014"' in client.get("/items/AC-0028").text
    assert "No test is linked to this AC." in client.get("/items/AC-0043").text


def test_ask_finds_evidence_without_a_model_call():
    # Step 1 is retrieval only (free). Step 2, the paid answer, is not exercised here.
    text = client.get("/ask", params={"q": "What happens after a payment timeout?"}).text
    assert 'id="pack-1"' in text
    assert "Answer from this evidence" in text


def test_ask_answer_needs_a_question():
    assert client.post("/ask", data={"q": ""},
                       headers={"origin": "http://localhost"}).status_code == 400


def test_another_site_cannot_post_or_reach_the_app_by_another_name():
    for headers in ({"origin": "https://evil.example"}, {"origin": "null"}, {}):
        assert client.post("/ask", data={"q": "x"}, headers=headers).status_code == 403
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400


def test_navigation_marks_where_you_are():
    assert '<a href="/" aria-current="page">Releases</a>' in client.get("/").text
    assert '<a href="/" aria-current="true">Releases</a>' in client.get("/items/REQ-009").text
    golden = client.get("/review/golden").text
    assert '<a href="/review/golden" aria-current="page">' in golden
    assert '<a href="/review">' in golden


def test_item_page_links_back_to_the_release_it_blocks():
    for item in ("DEF-0010", "REQ-009"):
        assert 'href="/releases/R26.10#BLOCKED-OPEN_S1_DEFECT"' in client.get(f"/items/{item}").text


def test_every_rule_is_explained_in_words():
    with engine().connect() as conn:
        for release in ("R26.10", "R26.11", "R27.01"):
            assert {r["rule"] for r in assess(conn, release).reasons} <= set(RULE_TEXT)
