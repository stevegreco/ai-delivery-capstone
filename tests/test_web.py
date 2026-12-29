"""W8-01: smoke tests for the reviewer view. Each route renders against the reference data."""

import json
import re
import shutil
import subprocess
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from fastapi.testclient import TestClient
from sqlalchemy import text

from delivery_assurance.readiness import BLOCKING_GAP_RULES, assess
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.traceability import requirement_gaps
from delivery_assurance.web.app import RULES, app
from delivery_assurance.web.core import PROJECT, TAPROOT, db, engine, taproot_url
from delivery_assurance.web.nav import NAV, current
from delivery_assurance.web.palettes import DEFAULT, PALETTES
from delivery_assurance.web.reasons import gap_rows, reason_rows
from test_review_tests import generated

client = TestClient(app, base_url="http://localhost")   # the app answers only to its own address


def test_home_renders():
    response = client.get("/p/REFERENCE/releases")
    assert response.status_code == 200
    assert "<h1>No release is ready yet</h1>" in response.text


def test_design_system_assets_are_served():
    home = client.get("/p/REFERENCE/releases").text
    for path in (f"{taproot_url('tokens')}/dist/css/tokens.css",
                 f"{taproot_url('web-components')}/src/index.js"):
        assert path in home and client.get(path).status_code == 200
    assert client.get("/static/app/app.css").status_code == 200


def test_home_lists_each_release_with_its_decision():
    text = client.get("/p/REFERENCE/releases").text
    for release in ("R26.10", "R26.11", "R27.01"):
        assert f'href="/p/REFERENCE/releases/{release}"' in text
    assert "Blocked" in text
    assert "How this app works" in text


def test_readiness_links_blocked_reason_to_its_defect():
    # W8-01 done-when: BLOCKED -> the exact defect in two clicks (G-007: DEF-0010 blocks R26.10).
    text = client.get("/p/REFERENCE/releases/R26.10").text
    assert "Open S1 defect" in text
    assert 'id="BLOCKED-OPEN_S1_DEFECT"' in text
    assert 'href="/p/REFERENCE/items/DEF-0010"' in text


def test_unknown_release_is_404():
    assert client.get("/p/REFERENCE/releases/R99.99").status_code == 404


def test_coverage_page_shows_priorities_and_gaps():
    text = client.get("/p/REFERENCE/releases/R26.10/coverage").text
    assert "Coverage by priority" in text
    with engine().connect() as conn:
        gaps = [g["requirement"] for g in requirement_gaps(conn, "R26.10", PROJECT)]
    assert gaps and all(f'<span class="id">{req}</span>' in text for req in gaps)


def test_defect_page_traces_up_to_requirement():
    text = client.get("/p/REFERENCE/items/DEF-0010").text
    assert 'href="/p/REFERENCE/items/TC-0014"' in text
    assert 'href="/p/REFERENCE/items/REQ-009"' in text
    assert "defects.csv" in text  # the record cites its source row


def test_every_kind_of_item_renders():
    for item in ("REQ-009", "AC-0009", "TC-0014", "EX-00001", "TR-00001"):
        assert client.get(f"/p/REFERENCE/items/{item}").status_code == 200, item


def test_unknown_item_is_404():
    assert client.get("/p/REFERENCE/items/REQ-999").status_code == 404
    assert client.get("/p/REFERENCE/items/NOPE-1").status_code == 404


def test_errors_are_pages_with_a_way_back():
    response = client.get("/p/REFERENCE/items/NOPE-1")
    assert response.headers["content-type"].startswith("text/html")
    assert "unknown item NOPE-1" in response.text
    assert "Back to releases" in response.text


def test_ac_page_links_its_tests():
    assert 'href="/p/REFERENCE/items/TC-0014"' in client.get("/p/REFERENCE/items/AC-0028").text
    assert "No test is linked to this criterion." in client.get("/p/REFERENCE/items/AC-0043").text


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
    def here(path: str) -> list[tuple[str, str]]:
        nav = browser().get(path).text.split('aria-label="Main"')[1].split("</nav>")[0]
        return re.findall(r'<a href="([^"]+)" aria-current="(\w+)"', nav)

    releases = "/p/REFERENCE/releases"
    assert here(releases) == [(releases, "page")]
    assert here("/p/REFERENCE/items/REQ-009") == here("/p/REFERENCE/releases/R26.11") == [(releases, "true")]
    assert here("/review") == [("/review", "page")]
    assert here("/draft") == here("/review/history") == [("/review", "true")]
    assert here("/review/golden") == here("/runs") == [("/quality", "true")]      # the longest address wins


def test_every_navigation_entry_leads_to_its_page():
    for _, links in NAV:
        for link in links:
            assert current(link.at(PROJECT)) == link and client.get(link.at(PROJECT)).status_code == 200, link


def test_the_release_you_opened_stays_chosen():
    new = browser()
    coverage = new.get("/p/REFERENCE/releases/R26.11/coverage").text
    assert 'label="Release" value="/p/REFERENCE/releases/R26.11/coverage"' in coverage
    assert '<option value="/p/REFERENCE/releases/R27.01/coverage">R27.01</option>' in coverage
    assert 'label="Release" name="release" value="R26.11"' in new.get("/draft").text
    new.get("/p/REFERENCE/releases")                                   # all releases
    assert 'label="Release" name="release" value="all"' in new.get("/draft").text
    # Not a release: ignored.
    assert "R99.99" not in browser().get("/draft", headers={"cookie": "release-REFERENCE=R99.99"}).text


def test_item_page_leads_with_the_release_you_came_from():
    # Nothing chosen yet: the worst reason in any release.
    assert "R26.10 · Blocked" in browser().get("/p/REFERENCE/items/DEF-0010").text
    new = browser()
    new.get("/p/REFERENCE/releases/R27.01")
    crumbs = new.get("/p/REFERENCE/items/REQ-117").text
    assert "R27.01 · Blocked" in crumbs and "SQL query (UNCOVERED_RELEASE_BLOCKING)" in crumbs


def test_requirement_trace_names_the_latest_run_and_its_evidence():
    text = browser().get("/p/REFERENCE/items/REQ-009").text
    assert 'href="/p/REFERENCE/items/EX-' in text and "evidence://EX-" in text


def test_runs_page_shows_the_call_log():
    text = browser().get("/runs").text
    assert "Spend so far" in text and "Recent AI calls" in text
    assert '<a href="/quality" aria-current="true">' in text and '<ds-link href="/quality">' in text


def test_item_page_links_back_to_the_release_it_blocks():
    for item in ("DEF-0010", "REQ-009"):
        assert 'href="/p/REFERENCE/releases/R26.10#BLOCKED-OPEN_S1_DEFECT"' in client.get(f"/p/REFERENCE/items/{item}").text


def test_every_rule_is_listed_with_its_own_impact():
    with engine().connect() as conn:
        for release in ("R26.10", "R26.11", "R27.01"):
            for reason in assess(conn, release).reasons:
                assert RULES[reason["rule"]].impact == reason["impact"]
    text = client.get("/p/REFERENCE/releases/R27.01").text     # no S1 defect is open there, so that rule passed
    s1 = text[text.index("Open S1 defect"):]
    assert ">Pass<" in s1[:s1.index("</tr>")]


def test_the_theme_is_set_before_the_page_is_drawn():
    text = client.get("/p/REFERENCE/releases").text
    assert '<html lang="en" data-palette="tidal" data-theme="light" ' in text
    assert text.index("theme.js") < text.index("tokens.css") < text.index('id="theme"')


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_an_old_saved_theme_or_palette_still_gives_a_working_page():
    """theme.js in a stand-in browser. Earlier versions could save "system" and other palettes."""
    script = Path(__file__).parents[1] / "src/delivery_assurance/web/static/theme.js"
    run = """
const [file, saved] = process.argv.slice(1);
const store = JSON.parse(saved), root = { dataset: { palette: "tidal", theme: "light", palettes: "tidal pine" } }, on = {};
const label = {}, button = { addEventListener: (_, f) => (on.click = f) };
const looks = { addEventListener: (_, f) => (on.pick = f) }, radio = { value: "pine" };
globalThis.localStorage = { getItem: (k) => { if (store.blocked) throw 1; return store[k] ?? null; },
                            setItem: (k, v) => { if (store.blocked) throw 1; store[k] = v; } };
globalThis.document = { documentElement: root, addEventListener: (_, f) => (on.ready = f),
                        getElementById: (id) => ({ theme: button, "theme-label": label, looks })[id],
                        querySelectorAll: () => [radio] };
globalThis.addEventListener = () => {};
eval(require("fs").readFileSync(file, "utf8"));
on.ready();
const first = { ...root.dataset };
on.click();
on.pick({ target: radio });
console.log(JSON.stringify([first.theme, first.palette, root.dataset.theme, label.textContent,
                            root.dataset.palette, radio.checked, store["app-palette"] ?? null]));
"""
    for saved, theme, palette in (({}, "light", "tidal"), ({"theme": "system"}, "light", "tidal"),
                                  ({"theme": "dark", "app-palette": "pine"}, "dark", "pine"),
                                  ({"palette": "pine", "app-palette": "gone"}, "light", "tidal"),
                                  ({"blocked": True}, "light", "tidal")):
        out = subprocess.run(["node", "-e", run, str(script), json.dumps(saved)], capture_output=True, text=True, check=True)
        other = {"light": "dark", "dark": "light"}[theme]
        assert json.loads(out.stdout) == [theme, palette, other, f"{theme.capitalize()} theme",
                                          "pine", True, None if "blocked" in saved else "pine"], saved


def test_the_palette_choices_match_what_taproot_ships():
    text = client.get("/p/REFERENCE/releases").text
    files = {p.key: p for p in PALETTES if p.file}
    assert set(files) == {f.stem for f in (TAPROOT / "tokens/dist/css/palettes").glob("*.css")}
    assert re.findall(r"palettes/(\w+)\.css", text) == list(files)
    assert re.findall(r'name="palette" value="(\w+)"', text) == [p.key for p in PALETTES] and DEFAULT in files
    for p in PALETTES:
        css = client.get(f"{taproot_url('tokens')}/dist/css/" + (f"palettes/{p.key}.css" if p.file else "tokens.css"))
        assert css.status_code == 200
        assert re.search(r"background-action-primary-default: (#\w+)", css.text)[1] == p.swatch, p.key
    # The app's changes come last, and none of them sets a color: that would undo every palette.
    assert text.index("palettes/") < text.index("taproot-overrides.css") < text.index("app.css")
    assert not re.search(r"#[0-9a-f]{3,8}\b|--ds-[\w-]+:", client.get("/static/app/taproot-overrides.css").text)


def test_sidebar_groups_its_links():
    text = client.get("/p/REFERENCE/releases").text
    assert (text.index("Release work") < text.index("AI drafts") < text.index("Find out")
            < text.index("Traceability") < text.index("System") < text.index("AI quality"))


def test_ai_text_is_labeled_and_a_decision_is_not():
    page = client.get("/p/REFERENCE/releases/R26.11").text
    assert "Written by AI" in page or "No AI summary has been written" in page
    # Violet (the "info" badge) is only for text an AI wrote.
    for path in ("/", "/p/REFERENCE/releases/R26.10/coverage", "/p/REFERENCE/items/DEF-0010", "/p/REFERENCE/traceability?release=R26.11", "/review/history"):
        assert 'variant="info"' not in client.get(path).text, path


def test_item_page_folds_technical_details_and_explains_the_rule():
    text = client.get("/p/REFERENCE/items/DEF-0010").text
    assert "The rule</h2>" in text and "the same data always gives the same answer" in text
    assert "The exact SQL rule" in text and "Every stored field" in text


def test_a_requirement_shows_where_its_evidence_stops():
    gap = client.get("/p/REFERENCE/items/REQ-090").text
    assert "Where the evidence stops" in gap and "2 linked, 0 active" in gap and "The gap" in gap
    assert "How to close the gap" in gap
    covered = client.get("/p/REFERENCE/items/REQ-009").text
    assert "The gap" not in covered and "How to close the gap" not in covered


def test_ask_page_says_which_step_is_free_without_cli_jargon():
    text = client.get("/ask", params={"q": "What happens after a payment timeout?"}).text
    assert "Find sources, free" in text and "Answer from this evidence (paid)" in text
    assert "uv run ground" not in text


def test_explore_shows_all_views_and_connects_requirements_acs_and_tests():
    tree = client.get("/p/REFERENCE/traceability").text
    assert "Connected tree" in tree
    assert "REQ-009" in tree and "AC-0028" in tree and "TC-0014" in tree and "DEF-0010" in tree
    for view in ("requirements", "acs", "tests", "defects"):
        resp = client.get("/p/REFERENCE/traceability", params={"view": view})
        assert resp.status_code == 200, view
    filtered = client.get("/p/REFERENCE/traceability", params={"q": "DEF-0010"}).text
    assert "REQ-009" in filtered
    healthy = client.get("/p/REFERENCE/traceability", params={"health": "healthy", "release": "R26.10"}).text
    assert "No issues found by the rules" in healthy


def test_explore_labels_are_the_readiness_rules_answer_per_release():
    """W6-02 D9: Explore's label for each requirement is the worst non-INFO impact the rules give
    it in that release, and nothing else (the ADR 0008 Dec 17 deviation, fixed)."""
    from delivery_assurance.web.explore import LABELS, load_explorer
    with engine().connect() as conn:
        for release in ("R26.10", "R26.11", "R27.01"):
            worst = {}
            for r in assess(conn, release).reasons:
                if r["impact"] != "INFO" and (r["requirement"] not in worst or r["impact"] == "BLOCKED"
                                              or (r["impact"] == "REVIEW_REQUIRED" and worst[r["requirement"]] == "ACCEPTED_RISK")):
                    worst[r["requirement"]] = r["impact"]
            for req in load_explorer(conn, release, PROJECT)["requirements"]:
                assert req["health_label"] == LABELS[worst.get(req["external_id"])][1], (release, req["external_id"])
            # A requirement whose only reason is an open S3/S4 defect has no issue (the old
            # Explore code called it "Needs attention").
            minor_only = {r["requirement"] for r in assess(conn, release).reasons
                          if r["impact"] == "INFO"} - set(worst)
            labels = {q["external_id"]: q["health_label"] for q in load_explorer(conn, release, PROJECT)["requirements"]}
            assert minor_only and all(labels[q] == "No issues found by the rules" for q in minor_only)


def test_explore_shows_no_readiness_label_across_all_releases():
    page = client.get("/p/REFERENCE/traceability", params={"release": "all", "view": "requirements"}).text
    assert "Readiness is decided per release" in page and "Pick a release" in page
    assert ">Blocked<" not in page and "No issues found by the rules" not in page


def test_coverage_tables_link_straight_to_drafting():
    text = client.get("/p/REFERENCE/releases/R26.10/coverage").text
    assert 'href="/draft/test/' in text
    assert 'href="/draft/ac/' in text
    assert 'href="/p/REFERENCE/traceability?release=R26.10"' in text


def test_home_lists_the_work_that_waits_and_where_to_do_it():
    text = client.get("/p/REFERENCE/releases").text
    needs = text[text.index("Needs a person"):text.index("How this app works")]
    assert 'href="/draft?release=all#tests"' in needs and 'href="/draft?release=all#criteria"' in needs
    hub = client.get("/draft?release=all").text
    for section, what in (("tests", "approved criteria have no active test"), ("criteria", "criteria are still drafts")):
        n = re.search(rf'(\d+)</span> {what}', needs)[1]      # the same number where the link leads
        assert f"({n})</span>" in hub[hub.index(f'id="{section}"'):].split("</h2>")[0]


def test_every_reason_is_on_the_release_page_once_with_its_rule_to_link_to():
    with engine().connect() as conn:
        for release in ("R26.10", "R26.11", "R27.01"):
            result = assess(conn, release)
            rows = reason_rows(conn, release, result.reasons, PROJECT)
            assert {rule: len(r) for rule, r in rows.items()} == Counter(r["rule"] for r in result.reasons)
            text = client.get(f"/p/REFERENCE/releases/{release}").text
            assert text.count('<tr class="reason"') == len(result.reasons)
            for r in result.reasons:
                assert text.count(f'id="{r["impact"]}-{r["rule"]}"') == 1


def test_a_gap_leads_to_its_nearest_next_step():
    def gap(requirement: str, conn) -> tuple[str, str]:
        row, = gap_rows(conn, [{"requirement": requirement, "priority": "P0"}], PROJECT)
        return row.action, row.href

    with engine().connect() as conn:
        tx = conn.begin()
        ensure_review_tables(conn)
        conn.execute(text("UPDATE test_candidate SET status = 'REJECTED' WHERE requirement = 'REQ-059'"))
        conn.execute(text("UPDATE ac_candidate SET status = 'REJECTED' WHERE requirement = 'REQ-059'"))
        assert gap("REQ-059", conn) == ("See tests", "/p/REFERENCE/items/REQ-059")
        unlink = "DELETE FROM trace_link USING requirement r WHERE r.id = requirement_id AND r.external_id = 'REQ-059'"
        conn.execute(text(unlink))
        assert gap("REQ-059", conn) == ("Draft tests", "/draft?q=REQ-059#tests")
        draft = generated(conn, requirement="REQ-059", source_ac="AC-0185")
        assert gap("REQ-059", conn) == ("Review draft", f"/review/T{draft}")
        tx.rollback()


def test_coverage_agrees_with_the_rule_about_what_blocks():
    with engine().connect() as conn:
        for release in ("R26.10", "R26.11", "R27.01"):
            blocking = [r for r in assess(conn, release).reasons
                        if r["rule"] in BLOCKING_GAP_RULES and r["impact"] == "BLOCKED"]
            text = client.get(f"/p/REFERENCE/releases/{release}/coverage").text
            group = text[text.index("Requirements with no active test"):].split("</table>")[0]
            assert group.count('<tr class="reason"') == len(blocking)
            assert all(r["requirement"] in group for r in blocking)


def test_release_pages_when_nothing_blocks():
    """No release is clear in the reference data, so clear one in a transaction that is undone."""
    with engine().connect() as conn:
        tx = conn.begin()
        ensure_review_tables(conn)
        app.dependency_overrides[db] = lambda: conn
        try:
            conn.execute(text("UPDATE defect SET status = 'CLOSED'"))
            conn.execute(text("UPDATE release_scope SET in_scope = false FROM requirement r "
                              "WHERE r.id = requirement_id AND r.external_id IN "
                              "('REQ-005', 'REQ-021', 'REQ-059', 'REQ-065', 'REQ-072')"))
            page = client.get("/p/REFERENCE/releases/R26.10").text
            assert "Nothing blocks this release, but 16 things need a person" in page   # 14 + 2 stale (W6-02)
            assert re.search(r'<details class="fold"[^>]* open>', page) and "What blocks it" not in page
            assert "block this release" not in client.get("/p/REFERENCE/releases/R26.10/coverage").text

            # Down to one requirement no rule has anything to say about: ready.
            named = [r["requirement"] for r in assess(conn, "R26.10").reasons if r["impact"] != "INFO"]
            conn.execute(text("""UPDATE release_scope SET in_scope = false WHERE requirement_id <> (
                SELECT r.id FROM requirement r JOIN release_scope rs ON rs.requirement_id = r.id AND rs.in_scope
                JOIN release rel ON rel.id = rs.release_id AND rel.external_id = 'R26.10'
                WHERE r.external_id <> ALL(:named) ORDER BY r.id LIMIT 1)"""), {"named": named})
            assert "Nothing blocks this release or needs review." in client.get("/p/REFERENCE/releases/R26.10").text
            home = client.get("/p/REFERENCE/releases").text
            assert "1 of 3 releases ready" in home and "The rules call R26.10 ready" in home

            # Nothing in scope means nothing was checked, so it is not ready (W7-03 D7).
            conn.execute(text("UPDATE release_scope SET in_scope = false"))
            page = client.get("/p/REFERENCE/releases/R26.10").text
            assert "Nothing blocks this release, but 1 thing needs a person" in page
            assert "Nothing is in scope" in page and 'id="REVIEW_REQUIRED-NO_SCOPE"' in page
            assert client.get("/p/REFERENCE/releases/R26.10/coverage").status_code == 200
        finally:
            app.dependency_overrides.clear()
            tx.rollback()


def test_an_answer_shows_its_claims_and_links_each_citation_to_its_passage(monkeypatch):
    """The paid step with a stand-in for the model, so nothing is spent."""
    from types import SimpleNamespace as Made

    from delivery_assurance.web import app as web

    call = Made(model="m", input_tokens=1, output_tokens=1, latency_ms=1, cost_usd=None, call_id=1, prompt_version="p@v1")
    def fake(pack, *args, **kwargs):
        claim = Made(text="A timeout does not prove failure.", cites=[1])
        return Made(status="FLAGGED", pack=pack, error=None, output_id=7, answer_call=call, judge_call=None,
                    answer=Made(claims=[claim], not_covered=["Refund timing"]), problems=[],
                    verdicts=[Made(claim=1, verdict="PARTIAL", reason="Half of it.")])

    monkeypatch.setattr(web, "ground", fake)
    page = client.post("/ask", data={"q": "What happens after a payment timeout?"},
                       headers={"origin": "http://localhost"})
    assert page.status_code == 200, page.text
    assert 'href="#pack-1"' in page.text and 'id="pack-1"' in page.text
    assert "Check it before you rely on it" in page.text and "Refund timing" in page.text


def test_an_accepted_risk_is_shown_apart_with_who_and_why():
    """W6-02: one S2 accepted, in a transaction that is undone."""
    from delivery_assurance.risk_acceptance import record
    with engine().connect() as conn:
        tx = conn.begin()
        ensure_review_tables(conn)
        app.dependency_overrides[db] = lambda: conn
        try:
            ra = record(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038",
                        accepted_by="Test Fixture", reason="workaround in runbook")
            page = client.get("/p/REFERENCE/releases/R27.01").text
            assert "Accepted risks" in page and f"accepted by Test Fixture (RA-{ra}): workaround in runbook" in page
            blocking = page[page.index("What blocks it"):page.index("Accepted risks")]
            assert "DEF-0038" not in blocking and "DEF-0042" in blocking
            # Cut the release down to that one defect: ready, with the risk named.
            conn.execute(text("UPDATE defect SET status = 'CLOSED' WHERE external_id <> 'DEF-0038'"))
            conn.execute(text("UPDATE release_scope SET in_scope = false FROM requirement r "
                              "WHERE r.id = requirement_id AND r.external_id <> 'REQ-038'"))
            # A P2 isn't checked for tests or runs; its open S2 defect still counts.
            conn.execute(text("UPDATE requirement SET priority = 'P2' WHERE external_id = 'REQ-038'"))
            conn.execute(text("UPDATE release_scope SET release_blocking = false"))
            page = client.get("/p/REFERENCE/releases/R27.01").text
            assert "Ready with accepted risk" in page and "ready with 1 accepted risk" in page
        finally:
            app.dependency_overrides.clear()
            tx.rollback()


def test_the_release_page_shows_the_latest_ai_summary_and_says_when_it_is_out_of_date():
    """W6-02 D7: a stored summary, written straight to the table in a transaction that is undone."""
    from delivery_assurance.llm.usage import LlmCall, UsageBase
    from delivery_assurance.readiness_summary import ReadinessSummary, fingerprint
    with engine().connect() as conn:
        tx = conn.begin()
        ensure_review_tables(conn)
        UsageBase.metadata.create_all(conn, checkfirst=True)
        app.dependency_overrides[db] = lambda: conn
        try:
            call = conn.execute(LlmCall.__table__.insert().values(
                provider="test", model="m", prompt_version="p", prompt_hash="h", input_tokens=1,
                output_tokens=1, cache_read_tokens=0, cache_write_tokens=0, latency_ms=1
            ).returning(LlmCall.id)).scalar_one()
            claims = {"blocking": [{"text": "An S2 defect blocks it.", "cites": [1]}], "needs_review": [],
                      "accepted_risk": [], "covered": [], "not_covered": ["No owners."]}
            row = dict(project=PROJECT, release="R27.01", fingerprint=fingerprint(assess(conn, "R27.01")),
                       decision="BLOCKED", pack=[{"kind": "REASON", "text": "t", "ids": ["DEF-0038"]}],
                       info_count=2, prompt_version="p", answer_call_id=call, summary=claims,
                       problems=[], verdicts=[{"claim": 1, "verdict": "PARTIAL", "softens": True, "reason": "says less"}],
                       status="FLAGGED")
            conn.execute(ReadinessSummary.__table__.insert().values(**row))
            page = client.get("/p/REFERENCE/releases/R27.01").text
            assert "Written by AI" in page and "An S2 defect blocks it." in page
            assert 'href="/p/REFERENCE/items/DEF-0038"' in page and "Judge: Partially supported, softens" in page
            assert "Out of date" not in page and "Ambiguity: " in page
            conn.execute(text("UPDATE defect SET status = 'CLOSED' WHERE external_id = 'DEF-0038'"))
            assert "Out of date" in client.get("/p/REFERENCE/releases/R27.01").text
            # A summary whose judge call failed is withheld, claims and label too.
            conn.execute(ReadinessSummary.__table__.insert().values(**{**row, "status": "ERROR", "verdicts": [],
                                                                       "error": "MalformedOutput: judge"}))
            page = client.get("/p/REFERENCE/releases/R27.01").text
            assert "Summary withheld" in page and "An S2 defect blocks it." not in page
            assert "Written by AI" not in page
        finally:
            app.dependency_overrides.clear()
            tx.rollback()


def test_an_accepted_p0_gap_keeps_its_words_and_stops_blocking_on_every_page():
    """PR #55 review: an accepted UNCOVERED_P0 (REQ-090) next to a still-blocking S2 in R26.11."""
    from delivery_assurance.risk_acceptance import record
    with engine().connect() as conn:
        tx = conn.begin()
        ensure_review_tables(conn)
        app.dependency_overrides[db] = lambda: conn
        try:
            ra = record(conn, "R26.11", "UNCOVERED_P0", "REQ-090", accepted_by="Test Fixture", reason="manual check")
            [row] = reason_rows(conn, "R26.11", [r for r in assess(conn, "R26.11").reasons
                                                 if r["item"] == "REQ-090" and r["rule"] == "UNCOVERED_P0"], PROJECT)["UNCOVERED_P0"]
            assert row.more.count("accepted by Test Fixture") == 1 and f"(RA-{ra})" in row.more
            assert "Risk accepted by" not in row.what and "TC-0119" in row.what + row.more
            page = client.get("/p/REFERENCE/releases/R26.11").text
            # Each section's first row carries its anchor, and the rules table links to it.
            assert 'id="ACCEPTED_RISK-UNCOVERED_P0"' in page and 'href="#ACCEPTED_RISK-UNCOVERED_P0"' in page
            # The coverage page agrees: REQ-090 no longer blocks, REQ-074 still does.
            coverage = client.get("/p/REFERENCE/releases/R26.11/coverage").text
            group = coverage[coverage.index("Requirements with no active test"):].split("</table>")[0]
            assert "REQ-074" in group and "REQ-090" not in group
        finally:
            app.dependency_overrides.clear()
            tx.rollback()


def test_a_rule_with_accepted_and_blocking_rows_anchors_both_sections():
    from delivery_assurance.risk_acceptance import record
    with engine().connect() as conn:
        tx = conn.begin()
        try:
            record(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038", accepted_by="Test Fixture", reason="r")
            rows = reason_rows(conn, "R27.01", assess(conn, "R27.01").reasons, PROJECT)["OPEN_S2_DEFECT"]
            assert {r.anchor for r in rows if r.anchor} == {"BLOCKED-OPEN_S2_DEFECT", "ACCEPTED_RISK-OPEN_S2_DEFECT"}
        finally:
            tx.rollback()


def test_stale_heading_covers_passes_with_no_date():
    # PR #57 review: "passed before a change" contradicted rows whose dates are unknown.
    with engine().connect() as conn:
        tx = conn.begin()
        ensure_review_tables(conn)
        app.dependency_overrides[db] = lambda: conn
        try:
            conn.execute(text("""UPDATE test_execution SET executed_at = NULL WHERE test_case_id =
                                 (SELECT id FROM test_case WHERE external_id = 'TC-0149')"""))
            page = client.get("/p/REFERENCE/releases/R26.11").text
            assert "may be out of date" in page and "before a change" not in page
            assert "Last pass can&#39;t be shown to be current" in page
        finally:
            app.dependency_overrides.pop(db, None)
            tx.rollback()


def test_the_app_creates_missing_tables_once_and_commits_them(monkeypatch):
    """On an older database a page's open transaction must not be what creates a table: a background
    run on another connection would wait for that page forever."""
    from delivery_assurance.web import core
    done = []

    class Fake:
        def begin(self):
            return self

        def __enter__(self):
            return "conn"

        def __exit__(self, *error):
            done.append("committed")

    fake = Fake()
    monkeypatch.setattr(core, "get_engine", lambda: fake)
    monkeypatch.setattr(core, "ensure_review_tables", lambda conn: (time.sleep(0.05), done.append(conn)))
    core.open_engine.cache_clear()
    try:
        with ThreadPoolExecutor(6) as pool:          # the first pages of a browser arrive together
            assert set(pool.map(lambda _: core.engine(), range(6))) == {fake}
    finally:
        core.open_engine.cache_clear()
    assert done == ["conn", "committed"]


def test_ask_points_to_the_records_a_question_names_before_anyone_pays():
    text = client.get("/ask", params={"q": "What tests are need for r27.01?"}).text
    assert 'href="/p/REFERENCE/releases/R27.01/coverage"' in text and 'href="/p/REFERENCE/releases/R27.01"' in text
    assert text.index("/releases/R27.01/coverage") < text.index("Answer from this evidence")
    text = client.get("/ask", params={"q": "Do CR-011 and REQ-117 matter, unlike REQ-9999 or P1?"}).text
    assert 'href="/p/REFERENCE/changes/CR-011"' in text and 'href="/p/REFERENCE/items/REQ-117"' in text
    assert "/items/REQ-9999" not in text and "/items/P1" not in text
    assert "Your project's records" not in client.get("/ask", params={"q": "What happens after a timeout?"}).text


def test_an_answer_with_no_claims_does_not_look_checked(monkeypatch):
    from types import SimpleNamespace as Made

    from delivery_assurance.web import app as web

    call = Made(model="m", input_tokens=1, output_tokens=1, latency_ms=1, cost_usd=None, call_id=1, prompt_version="p@v1")
    monkeypatch.setattr(web, "ground", lambda pack, **kw: Made(
        status="OK", pack=pack, error=None, output_id=7, answer_call=call, judge_call=None, problems=[], verdicts=[],
        answer=Made(claims=[], not_covered=["Nothing on R27.01."])))
    page = client.post("/ask", data={"q": "What tests are needed for R27.01?"}, headers={"origin": "http://localhost"}).text
    assert "0 of 0" not in page and "nothing to fact-check" in page
    assert "A second AI call compared" not in page and "/releases/R27.01/coverage" in page
