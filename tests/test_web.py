"""W8-01: smoke tests for the reviewer view. Each route renders against the reference data."""

from fastapi.testclient import TestClient

from delivery_assurance.readiness import assess
from delivery_assurance.web.app import RULES, app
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
    assert "Blocked" in text
    assert "How this app works" in text


def test_readiness_links_blocked_reason_to_its_defect():
    # W8-01 done-when: BLOCKED -> the exact defect in two clicks (G-007: DEF-0010 blocks R26.10).
    text = client.get("/releases/R26.10").text
    assert "Open S1 defect" in text
    assert 'id="BLOCKED-OPEN_S1_DEFECT"' in text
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


def browser() -> TestClient:
    """A new browser: no release opened yet."""
    return TestClient(app, base_url="http://localhost")


def test_navigation_marks_where_you_are():
    new = browser()
    assert '<a href="/" aria-current="page">Readiness</a>' in new.get("/").text
    assert '<a href="/" aria-current="true">Readiness</a>' in new.get("/items/REQ-009").text
    golden = new.get("/review/golden").text
    assert '<a href="/review/golden" aria-current="page">' in golden
    assert '<a href="/review">' in golden


def test_the_release_you_opened_stays_chosen():
    new = browser()
    coverage = new.get("/releases/R26.11/coverage").text
    assert 'label="Release" value="/releases/R26.11/coverage"' in coverage
    assert '<option value="/releases/R27.01/coverage">R27.01</option>' in coverage
    runs = new.get("/runs").text
    assert 'label="Release" value="/releases/R26.11"' in runs
    assert '<a href="/releases/R26.11">Readiness</a>' in runs
    new.get("/")                                   # all releases
    assert 'label="Release" value="/"' in new.get("/runs").text
    # Not a release: ignored.
    assert "R99.99" not in browser().get("/runs", headers={"cookie": "release=R99.99"}).text


def test_item_page_leads_with_the_release_you_came_from():
    # Nothing chosen yet: the worst reason in any release.
    assert "R26.10 · Blocked" in browser().get("/items/DEF-0010").text
    new = browser()
    new.get("/releases/R27.01")
    crumbs = new.get("/items/REQ-117").text
    assert "R27.01 · Blocked" in crumbs and "Exact SQL query (UNCOVERED_BLOCKING)" in crumbs


def test_requirement_trace_names_the_latest_run_and_its_evidence():
    text = browser().get("/items/REQ-009").text
    assert 'href="/items/EX-' in text and "evidence://EX-" in text


def test_runs_page_shows_the_call_log():
    text = browser().get("/runs").text
    assert "Spend so far" in text and "Recent AI calls" in text
    assert '<a href="/runs" aria-current="page">' in text


def test_item_page_links_back_to_the_release_it_blocks():
    for item in ("DEF-0010", "REQ-009"):
        assert 'href="/releases/R26.10#BLOCKED-OPEN_S1_DEFECT"' in client.get(f"/items/{item}").text


def test_every_rule_is_listed_with_its_own_impact():
    with engine().connect() as conn:
        for release in ("R26.10", "R26.11", "R27.01"):
            for reason in assess(conn, release).reasons:
                assert RULES[reason["rule"]].impact == reason["impact"]
    text = client.get("/releases/R27.01").text     # no S1 defect is open there, so that rule passed
    s1 = text[text.index("Open S1 defect"):]
    assert ">Pass<" in s1[:s1.index("</tr>")]


def test_the_theme_is_set_before_the_page_is_drawn():
    text = client.get("/").text
    assert text.index("theme.js") < text.index("tokens.css") < text.index('<ds-select id="theme"')


def test_palette_stylesheets_and_picker_are_served():
    text = client.get("/").text
    assert '<ds-select id="palette"' in text
    assert text.index('id="palette"') < text.index('id="theme"')
    for palette in ("pine", "spruce", "tidal"):
        path = f"{taproot_url('tokens')}/dist/css/palettes/{palette}.css"
        assert path in text and client.get(path).status_code == 200
        assert f'<option value="{palette}">' in text


def test_sidebar_separates_release_work_from_ai_audit():
    text = client.get("/").text
    assert "Release work" in text and "AI audit" in text
    assert text.index("Release work") < text.index("Readiness") < text.index("AI audit") < text.index("Golden matches")


def test_item_page_folds_technical_details_and_explains_the_rule():
    text = client.get("/items/DEF-0010").text
    assert "How this rule works" in text
    assert "Technical details: exact SQL rule and raw stored fields" in text


def test_ask_page_shows_numbered_steps_without_cli_jargon():
    text = client.get("/ask", params={"q": "What happens after a payment timeout?"}).text
    assert "Step 1: Search the documents (free)" in text
    assert "Step 2: Write a cited answer (uses AI)" in text
    assert "uv run ground" not in text


def test_explore_shows_all_views_and_connects_requirements_acs_and_tests():
    tree = client.get("/explore").text
    assert "Connected tree" in tree
    assert "REQ-009" in tree and "AC-0028" in tree and "TC-0014" in tree and "DEF-0010" in tree
    for view in ("requirements", "acs", "tests", "defects"):
        resp = client.get("/explore", params={"view": view})
        assert resp.status_code == 200, view
    filtered = client.get("/explore", params={"q": "DEF-0010"}).text
    assert "REQ-009" in filtered
    healthy = client.get("/explore", params={"health": "healthy"}).text
    assert "Covered and passing" in healthy


def test_coverage_tables_link_straight_to_drafting():
    text = client.get("/releases/R26.10/coverage").text
    assert 'href="/draft/test/' in text
    assert 'href="/draft/ac/' in text
    assert 'href="/explore?release=R26.10"' in text
