"""W8-09: every project's own pages, the changes page and the projects page.

The pages must say what the command-line reports say, and a page must never show a row of
another project, even when two projects use the same ID."""

import re
from html import unescape

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from delivery_assurance import change_impact, readiness, report
from delivery_assurance.adapters import ADAPTERS
from delivery_assurance.adapters.contract import CANONICAL
from delivery_assurance.traceability import run_sql
from delivery_assurance.web.app import app
from delivery_assurance.web.core import LABEL, db, engine
from delivery_assurance.web.projects import cannot_tell, mapping
from test_review_tests import generated

OTHERS = ("SET_A", "SET_B", "SET_C", "DEMO")
PROJECTS = ("REFERENCE", *OTHERS)


def browser() -> TestClient:
    return TestClient(app, base_url="http://localhost")


@pytest.fixture
def conn():
    """One connection for the test and the pages it opens, rolled back at the end."""
    with engine().connect() as c:
        app.dependency_overrides[db] = lambda: c
        yield c
        app.dependency_overrides.pop(db)
        c.rollback()


def words(html: str) -> str:
    """The text of a page, without its markup."""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split()).replace(" ,", ",")


def releases(conn, project: str) -> list[str]:
    return [r["release"] for r in run_sql(conn, "releases", project=project)]


def ids(conn, project: str) -> list[str]:
    """One item of every kind the project has."""
    found = [conn.execute(text(f"SELECT min(x.external_id) FROM {table} x JOIN project p ON p.id = x.project_id "
                               "WHERE p.key = :p"), {"p": project}).scalar()
             for table in ("requirement", "acceptance_criterion", "test_case", "defect", "test_execution", "trace_link")]
    return [i for i in found if i]


# --- Addresses ---------------------------------------------------------------------

@pytest.mark.parametrize("project", PROJECTS)
def test_every_page_of_every_project_opens_and_stays_in_it(conn, project):
    web, base = browser(), f"/p/{project}"
    paths = ["/releases", "/changes", "/traceability?release=all"]
    paths += [f"/traceability?view={v}&release=all" for v in ("requirements", "acs", "tests", "defects")]
    for release in releases(conn, project):
        paths += [f"/releases/{release}", f"/releases/{release}/coverage", f"/traceability?release={release}"]
    paths += [f"/items/{i}" for i in ids(conn, project)]
    for path in paths:
        page = web.get(base + path)
        assert page.status_code == 200, path
        main = page.text.split('<main')[1]
        assert set(re.findall(r'/p/([^/"]+)/', main)) <= {project}, path
        assert 'href="/items' not in main and 'href="/releases' not in main and 'href="/explore' not in main, path
        if project != "REFERENCE":
            offered = "ask|summary" if project == "DEMO" else "draft|review|ask|summary"
            assert not re.search(rf'(href|action)="/({offered})', main), path


def test_an_unknown_project_is_a_404_page():
    for path in ("/p/NOPE/releases", "/p/reference/releases", "/p/NOPE/items/REQ-009", "/p/NOPE/changes"):
        page = browser().get(path)
        assert page.status_code == 404 and "unknown project" in page.text and "Back to releases" in page.text


def test_an_id_of_another_project_is_a_404():
    assert browser().get("/p/DEMO/items/REQ-009").status_code == 404
    assert browser().get("/p/REFERENCE/items/REQ-901").status_code == 404
    assert browser().get("/p/SET_A/releases/R26.10").status_code == 404
    assert browser().get("/p/DEMO/changes/CR-041").status_code == 404


@pytest.mark.parametrize("old, new", [
    ("/releases", "/p/REFERENCE/releases"),
    ("/releases/R26.10", "/p/REFERENCE/releases/R26.10"),
    ("/releases/R26.10/coverage", "/p/REFERENCE/releases/R26.10/coverage"),
    ("/items/REQ-009", "/p/REFERENCE/items/REQ-009"),
    ("/explore?view=acs&release=R26.11&q=a%26b", "/p/REFERENCE/traceability?view=acs&release=R26.11&q=a%26b"),
])
def test_old_addresses_lead_to_the_reference_project(old, new):
    page = browser().get(old, follow_redirects=False)
    assert page.status_code == 307 and page.headers["location"] == new
    assert browser().get(old).status_code == 200


def test_a_release_or_change_opened_as_an_item_leads_to_its_own_page():
    web = browser()
    for item, page in (("Train-7", "releases/Train-7"), ("CR-901", "changes/CR-901")):
        assert web.get(f"/p/SET_C/items/{item}", follow_redirects=False).headers["location"] == f"/p/SET_C/{page}"


def test_each_project_remembers_its_own_release():
    web = browser()
    web.get("/p/REFERENCE/releases/R26.11")
    web.get("/p/SET_C/releases/Train-8")
    picked = 'label="Release" name="release" value="{}"'
    assert picked.format("R26.11") in web.get("/p/REFERENCE/traceability").text
    assert picked.format("Train-8") in web.get("/p/SET_C/traceability").text
    assert picked.format("all") in web.get("/p/DEMO/traceability").text


# --- Two projects, one ID ------------------------------------------------------------

def rename(conn, table: str, project: str, old: str, new: str) -> None:
    done = conn.execute(text(f"UPDATE {table} SET external_id = :new WHERE external_id = :old AND project_id = "
                             "(SELECT id FROM project WHERE key = :p)"), {"old": old, "new": new, "p": project})
    assert done.rowcount == 1, (table, old)


def test_the_same_id_in_two_projects_never_mixes(conn):
    """Set A's rows take IDs the reference project already uses. Both projects' pages must read
    exactly as before, apart from the new IDs."""
    web = browser()
    link = conn.execute(text("""
        SELECT r.external_id AS requirement, t.external_id AS test, d.external_id AS defect
        FROM defect d JOIN project p ON p.id = d.project_id AND p.key = 'SET_A'
        JOIN requirement r ON r.id = d.requirement_id
        JOIN test_case t ON t.requirement_id = r.id WHERE d.status = 'OPEN'
        ORDER BY d.external_id LIMIT 1""")).mappings().one()
    names = [("requirement", link["requirement"], "REQ-009"), ("test_case", link["test"], "TC-0014"),
             ("defect", link["defect"], "DEF-0010"), ("release", "R24.11", "R26.10")]
    paths = ["/releases", "/releases/R26.10", "/releases/R26.10/coverage", "/traceability?release=R26.10",
             "/items/REQ-009", "/items/TC-0014", "/items/DEF-0010"]

    def opened(project: str, back: bool = False) -> dict[str, list[str]]:
        """Each page's words, in any order: a list sorted by ID may put a renamed row elsewhere."""
        found = {}
        for path in paths:
            old = path
            for _, theirs, ours in names if back else ():
                old = old.replace(ours, theirs)
            page = web.get(f"/p/{project}{old}")
            assert page.status_code == 200, old
            # The rule list names each rule's first two rows, which depends on how IDs sort.
            shown = re.sub(r'<a href="#[^>]*>.*?</a>', "", page.text.split("<main")[1], flags=re.S)
            for _, theirs, ours in names if project == "SET_A" else ():
                shown = shown.replace(theirs, ours)
            found[path] = sorted(words(shown).split())
        return found

    reference, set_a = opened("REFERENCE"), opened("SET_A", back=True)
    for table, theirs, ours in names:
        rename(conn, table, "SET_A", theirs, ours)
    assert opened("REFERENCE") == reference
    assert opened("SET_A") == set_a


def test_the_same_change_id_in_two_projects_never_mixes():
    # CR-901 is a real clash: the demo's refund rule and Set C's step-up check.
    demo, set_c = (words(browser().get(f"/p/{p}/changes/CR-901").text) for p in ("DEMO", "SET_C"))
    assert "Refund window changes" in demo and "step-up authentication" not in demo
    assert "step-up authentication" in set_c and "Refund window changes" not in set_c


def test_a_draft_of_a_project_without_drafting_stays_out_of_review(conn):
    draft = generated(conn)
    conn.execute(text("UPDATE test_candidate SET project = 'SET_A' WHERE id = :id"), {"id": draft})
    page = browser().get(f"/review/T{draft}")
    assert page.status_code == 404 and "belongs to SET_A" in page.text


# --- Pages about the reference project only -------------------------------------------

def test_a_reference_only_page_says_so_when_you_come_from_another_project():
    web = browser()
    note = "This page shows the Reference project"
    assert note not in words(web.get("/ask").text)
    home = web.get("/p/SET_A/releases").text
    assert 'name="q" type="text"' not in home and "drafts to check" not in home
    for path in ("/ask", "/draft", "/review"):
        page = web.get(path).text
        assert note in words(page) and 'href="/p/SET_A/releases"' in page, path
        assert "<strong>Reference</strong></span>" in page            # the sidebar agrees
    for path in ("/projects", "/runs"):                                 # these are about every project
        page = web.get(path).text
        assert note not in words(page) and "<strong>Set A</strong></span>" in page, path
    web.get("/p/REFERENCE/releases")
    assert note not in words(web.get("/ask").text)
    web.get("/p/DEMO/releases")                                         # the demo has drafts, but no Ask
    assert note in words(web.get("/ask").text)
    for path in ("/draft", "/review", "/review/history", "/review/stale"):
        page = web.get(path).text
        assert "This page shows" not in words(page) and "<strong>Demo</strong></span>" in page, path


# --- The pages and the command line ---------------------------------------------------

@pytest.mark.parametrize("project", OTHERS)
def test_release_pages_agree_with_uv_run_readiness(conn, project):
    web = browser()
    for release in releases(conn, project):
        printed = readiness.render(readiness.assess(conn, release, project))
        decision = re.search(r"\*\*Decision: (\w+)\*\*", printed)[1]
        rules = {(i, r): int(n) for i, r, n in re.findall(r"^\| ([A-Z_]+) \| ([A-Z_0-9]+) \| (\d+) \|$", printed, re.M)}
        page = web.get(f"/p/{project}/releases/{release}").text
        assert f">{LABEL[decision]}</ds-badge>" in page
        assert set(re.findall(r'id="([A-Z_]+)-([A-Z_0-9]+)"', page)) == set(rules)
        assert page.count('<tr class="reason"') == sum(rules.values())
        assert LABEL[decision] in web.get(f"/p/{project}/releases").text


@pytest.mark.parametrize("project", OTHERS)
def test_coverage_pages_agree_with_uv_run_coverage_report(conn, project):
    for release in releases(conn, project):
        printed = report.render(release, project)
        page = browser().get(f"/p/{project}/releases/{release}/coverage").text
        gaps = re.findall(r"no active test: \*\*(\d+)\*\*", printed) or ["0", "0"]     # requirements, then criteria
        assert f"Requirements with no active test ({gaps[0]})" in words(page)
        listed = re.findall(r"^\| ([^| ]+) \| (?:P\d|-) \|", printed, re.M)
        assert len(listed) == int(gaps[0]) and page.count('<tr class="reason"') == len(listed)
        assert all(f'<span class="id">{r}</span>' in page for r in listed)
        criteria = re.search(r'id="criteria".*?<span class="count">(\d+)<', page, re.S)
        assert (criteria[1] if criteria else "0") == gaps[1]


@pytest.mark.parametrize("project", PROJECTS)
def test_changes_pages_agree_with_uv_run_change_impact(conn, project):
    web = browser()
    printed = change_impact.render(conn, project=project)
    impact, _, stale = printed.partition("## Stale tests")
    page = web.get(f"/p/{project}/changes").text
    actions = {a: n for n, a in re.findall(r"(\d+) ([A-Z_]+)", re.search(r"\*\*Actions:\*\* (.*)", printed)[1])}
    reports = re.split(r"^### ", impact, flags=re.M)[1:]
    if not reports:
        assert "No changes on record" in page
        return
    totals = re.findall(r"<div><b>(\d+)</b>", page)
    assert totals == [actions.get(a, "0") for a in change_impact.ACTION_ORDER]
    count = re.search(r"\*\*Stale tests:\*\* (\d+)", printed)
    assert f"{count[1]} test" in words(re.search(r"<h1>.*?</h1>", page)[0])
    rows = re.findall(r"^\| STALE_\w+ \| (\S+) \| (\S+) \|", stale, re.M)
    everything = page.split('hidden>Every test that is out of date<')[1].split("</table>")[0]
    assert everything.count("<tr>") - 1 == len(rows) and all(f">{t}<" in everything for t, _ in rows)
    # Every change for the small projects; the first ten of the reference project's 45.
    for section in reports[:10]:
        change = section.split(" ", 1)[0]
        page = web.get(f"/p/{project}/changes/{change}").text
        todo = page.split("<h2>What to do</h2>")[1].split("</section>")[0]
        listed = re.findall(r"^\| (?:DIRECT|POSSIBLE) \| \w+ \| \w+ \| (\S+) \|", section, re.M)
        assert sorted(re.findall(r'class="cite"[^>]*>([^<]+)<', todo)) == sorted(listed), change
        for chunk in re.findall(r"\[(DOC-07§\d)", section.split("\n\n")[1]):
            assert f'<span class="cite">{chunk}</span>' in page


def test_the_change_page_shows_the_scenario_of_section_26():
    """The walkthrough in demo/README.md, in the browser: the changed rule, what it reaches, the
    passes it makes out of date, and the release that needs review because of them."""
    web = browser()
    page = words(web.get("/p/DEMO/changes").text)
    assert "2 tests are out of date" in page and "CR-901: Business rule change" in page
    assert "Last passed on 2026-12-01, 7 days before CR-901 was requested." in page
    assert "DOC-07§3" in page and "Draft new tests with AI" in page
    release = words(web.get("/p/DEMO/releases/D27.01").text)
    assert "Needs review" in release and "4 things to clear" in release and "TC-901" in release and "TC-902" in release


def test_the_reference_changes_page_names_the_policy_conflicts_and_leads_to_drafting():
    page = browser().get("/p/REFERENCE/changes/CR-007").text
    assert "/draft?q=REQ-004&amp;release=all#tests" in page or "/draft?q=REQ-004&release=all#tests" in page
    assert "DOC-07 describes CR-011, CR-019 and CR-034 differently" in words(page)
    assert "disagrees with the change list" not in browser().get("/p/DEMO/changes").text


# --- Projects -------------------------------------------------------------------------

@pytest.mark.parametrize("adapter", ADAPTERS, ids=lambda a: a.key)
def test_the_projects_page_shows_what_the_adapter_does(conn, adapter):
    page = words(browser().get("/projects", params={"project": adapter.key}).text)
    rows = mapping(adapter)
    config = getattr(adapter, "config", None)
    assert {m.table for m in rows} == (set(config["tables"]) if config else set(CANONICAL))
    for m in rows:
        assert m.name in page and m.source in page
        assert all(note in page for note in m.because)
    for what, why in cannot_tell(rows):
        assert f"{what}, because {why}" in page
    for release in releases(conn, adapter.key):
        assert release in page


def test_the_projects_page_says_what_is_missing_and_warns():
    set_b = words(browser().get("/projects?project=SET_B").text)
    assert "Whether a pass is out of date, because its runs have no dates" in set_b
    assert "What a change affects, because no change list was supplied" in set_b
    assert "80 rows in test executions" in set_b and "work_item_history.csv" in set_b
    assert "Every card is a requirement" in set_b
    reference = words(browser().get("/projects?project=REFERENCE").text)
    assert "It supplies every kind of record the app reads." in reference
    assert browser().get("/projects?project=NOPE").status_code == 200
