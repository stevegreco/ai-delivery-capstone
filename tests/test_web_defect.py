"""W8-29 and W8-30: what a person can do on a defect's own page. Everything rolls back. No LLM calls."""

import pytest
from sqlalchemy import text

from delivery_assurance import defect_log, risk_acceptance
from delivery_assurance.defect_log import DefectLogError
from delivery_assurance.eval_golden import run_scenario
from delivery_assurance.golden import load_scenarios
from delivery_assurance.golden_scorers import Options
from delivery_assurance.readiness import assess
from delivery_assurance.rebuild import rebuild
from test_web_release import ME, R, accept, conn, plain  # noqa: F401  (fixture)
from test_web_reviews import client  # noqa: F401  (fixture)
from test_web_reviews import conn as database  # noqa: F401  (fixture)

# ruff: noqa: F811
AT = "/p/REFERENCE/items"


def test_the_risk_of_a_defect_can_be_accepted_on_its_page(client, conn):
    before = client.get(f"{AT}/DEF-0040").text
    assert "Accept the risk for R26.10" in before and "Blocks R26.10" in before
    done = accept(client, "OPEN_S2_DEFECT", "DEF-0040", **{"from": "item"})
    assert done.status_code == 303 and done.headers["location"].startswith(f"{AT}/DEF-0040?release=R26.10")
    page = client.get(done.headers["location"]).text
    assert "DEF-0040 no longer blocks R26.10. Recorded under Dana Lee’s name." in plain(page)
    assert "Accept the risk for R26.10" not in page and "Withdraw the accepted risk for R26.10" in page
    assert ("OPEN_S2_DEFECT", "DEF-0040") in risk_acceptance.current(conn, "R26.10", "REFERENCE")


def test_a_critical_defect_cannot_be_accepted_there(client, conn):
    page = client.get(f"{AT}/DEF-0010").text
    assert "Nobody can accept a critical defect" in page and "Accept the risk for" not in page


# --- Marked as fixed (W8-30) ------------------------------------------------------------------

def status(conn, defect):
    return conn.execute(text("""SELECT d.status FROM defect d JOIN project p ON p.id = d.project_id
        WHERE p.key = 'REFERENCE' AND d.external_id = :d"""), {"d": defect}).scalar_one()


def blocks(conn, release="R26.10"):
    return {r["item"] for r in assess(conn, release, "REFERENCE").reasons if r["impact"] == "BLOCKED"}


def fix(conn, defect="DEF-0010", action="FIX", **fields):
    return defect_log.record(conn, "REFERENCE", defect, action,
                             **{"person": ME, "note": "Ran it again", "build": "build-9001", **fields})


def send(client, defect="DEF-0010", **fields):
    return client.post(f"/p/REFERENCE/defects/{defect}", data={
        "action": "FIX", "seen": "0", "reviewer": ME, "build": "build-9001", "note": "Ran TC-0014 again", **fields})


def test_a_defect_can_be_marked_as_fixed_and_opened_again(client, conn):
    assert f'href="{AT}/DEF-0010#act"' in client.get(R).text and "DEF-0010" in blocks(conn)
    done = send(client)
    page = plain(client.get(done.headers["location"]).text)
    assert done.status_code == 303 and "DEF-0010 no longer counts against a release" in page
    assert "Marked as fixed by Dana Lee in build-9001 Ran TC-0014 again" in page
    assert status(conn, "DEF-0010") == "FIXED" and "DEF-0010" not in blocks(conn)
    assert send(client).status_code == 409                                              # a second click
    entry = defect_log.history(conn, "REFERENCE", "DEF-0010")[-1]["id"]
    back = send(client, action="REOPEN", seen=str(entry), note="It failed again")
    page = plain(client.get(back.headers["location"]).text)
    assert "counts against its releases again" in page and "Opened again by Dana Lee" in page
    assert status(conn, "DEF-0010") == "OPEN" and "DEF-0010" in blocks(conn)


@pytest.mark.parametrize("fields, why", [({"reviewer": " "}, "Your name is needed"), ({"note": ""}, "how the fix was checked"),
                                         ({"build": ""}, "The build that has the fix"), ({"seen": "7"}, "look again first"),
                                         ({"action": "DELETE"}, "Action must be")])
def test_an_incomplete_fix_is_refused_and_keeps_what_was_typed(client, conn, fields, why):
    answer = send(client, **fields)
    assert answer.status_code == 409 and why in plain(answer.text) and status(conn, "DEF-0010") == "OPEN"
    if fields.get("note") != "" and "action" not in fields:
        assert "Ran TC-0014 again" in answer.text


def test_only_an_open_defect_of_these_projects_can_be_fixed(client, conn):
    closed = conn.execute(text("""SELECT d.external_id FROM defect d JOIN project p ON p.id = d.project_id
        WHERE p.key = 'REFERENCE' AND d.status = 'CLOSED' LIMIT 1""")).scalar_one()
    for defect, action in ((closed, "FIX"), (closed, "REOPEN"), ("DEF-9999", "FIX")):
        with pytest.raises(DefectLogError):
            fix(conn, defect, action)
    with pytest.raises(DefectLogError, match="only"):
        defect_log.record(conn, "SET_A", "X", "FIX", person=ME, note="x", build="b")
    assert "Mark as fixed" not in client.get(f"{AT}/{closed}").text
    assert client.post("/p/REFERENCE/defects/REQ-001", data={"action": "FIX"}).status_code == 404
    refused = client.post("/p/REFERENCE/defects/DEF-0010", data={"action": "FIX"}, headers={"origin": "https://evil.example"})
    assert refused.status_code == 403


def test_a_fix_survives_a_rebuild(conn):
    fix(conn)
    fix(conn, "DEF-0040")
    fix(conn, "DEF-0040", "REOPEN")
    rebuild(conn)
    assert status(conn, "DEF-0010") == "FIXED" and status(conn, "DEF-0040") == "OPEN"


def test_the_evaluation_never_sees_a_fix(conn):
    """The golden scenarios are scored on the source files, whatever people marked in the app."""
    free = [s for s in load_scenarios() if s.category in ("DEFECT_IMPACT", "COVERAGE_GAP") or s.id in ("G-007", "G-008")]
    before = [run_scenario(conn, s, Options(skip_llm=True)) for s in free]
    opened = conn.execute(text("""SELECT d.external_id FROM defect d JOIN project p ON p.id = d.project_id
        WHERE p.key = 'REFERENCE' AND d.status IN ('OPEN', 'IN_PROGRESS')""")).scalars().all()
    for defect in opened:
        fix(conn, defect)
    assert "DEF-0010" not in blocks(conn)
    assert [run_scenario(conn, s, Options(skip_llm=True)) for s in free] == before
    assert any("S1 evidence" in str(row) for row in before)
    assert status(conn, "DEF-0010") == "FIXED"                                          # and the app still does
