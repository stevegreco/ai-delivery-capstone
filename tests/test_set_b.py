"""W7-03: Set B (Kanban) loads through set_b.toml, and coverage and readiness run on it.
Expected numbers are counted from the source files here, not copied from the output."""

import csv
from collections import Counter

import pytest
from sqlalchemy import text

from delivery_assurance import adapters
from delivery_assurance.adapters.tabular import TabularAdapter, read_xlsx
from delivery_assurance.db import get_engine
from delivery_assurance.readiness import assess
from delivery_assurance.rebuild import rebuild
from delivery_assurance.traceability import requirement_gaps

SOURCE = TabularAdapter(adapters.HERE / "set_b.toml").dir
CARDS = {c["Card ID"]: c for c in read_xlsx(SOURCE / "kanban_board.xlsx")[1]}


def rows(name: str) -> list[dict]:
    with (SOURCE / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module", autouse=True)
def rebuilt():
    with get_engine().begin() as c:
        rebuild(c)


@pytest.fixture
def conn():
    with get_engine().connect() as c:
        yield c


def test_everything_loads_and_only_the_missing_dates_are_reported(conn):
    counts = {t: conn.execute(text(f"""SELECT count(*) FROM {t} x JOIN project p ON p.id = x.project_id
                                       WHERE p.key = 'SET_B'""")).scalar_one()
              for t in ("requirement", "test_case", "trace_link", "test_execution", "defect")}
    pairs = {(r["Card ID"], r["Suite"]) for r in rows("test_results.csv")}
    assert counts == {"requirement": len(CARDS), "test_case": len(pairs), "trace_link": len(pairs),
                      "test_execution": len(rows("test_results.csv")), "defect": len(rows("defects.csv"))}
    issues = conn.execute(text("""SELECT d.check_name, d.severity, count(*) FROM dq_issue d
        JOIN ingestion_run r ON r.id = d.ingestion_run_id JOIN project p ON p.id = r.project_id
        WHERE p.key = 'SET_B' GROUP BY 1, 2""")).all()
    assert [tuple(i) for i in issues] == [("undated_run", "WARNING", 80)]


def test_readiness_follows_the_source_files(conn):
    result = assess(conn, "RC-2026.10", "SET_B")
    assert result.decision == "BLOCKED"
    found = {rule: {r["item"] for r in result.reasons if r["rule"] == rule}
             for rule in {r["rule"] for r in result.reasons}}
    open_defects = [d for d in rows("defects.csv") if d["State"] != "Closed"]
    runs = {r["Card ID"]: r for r in rows("test_results.csv")}   # a card's runs all agree
    urgent = {k for k, c in CARDS.items() if c["Priority"] in ("P0", "P1")}
    assert found == {
        "OPEN_S1_DEFECT": {d["Bug ID"] for d in open_defects if d["Severity"] == "S1"},
        "OPEN_S2_DEFECT": {d["Bug ID"] for d in open_defects if d["Severity"] == "S2"},
        "UNCOVERED_P0": {k for k in urgent - set(runs) if CARDS[k]["Priority"] == "P0"},
        "UNCOVERED_P1": {k for k in urgent - set(runs) if CARDS[k]["Priority"] == "P1"},
        **{f"LATEST_RUN_{o}": {f"{k}/{runs[k]['Suite']}" for k in urgent & set(runs) if runs[k]["Result"] == o}
           for o in ("FAIL", "BLOCKED")}}


def test_readiness_finds_the_risks_the_release_notes_name(conn):
    # release_notes.pdf §2: an open S1 on Notification Reliability, and a Profile card that is
    # Done with no execution evidence (KB-069 is P2, so it is a coverage gap, not a reason).
    [s1] = [r for r in assess(conn, "RC-2026.10", "SET_B").reasons if r["rule"] == "OPEN_S1_DEFECT"]
    assert (s1["item"], CARDS[s1["requirement"]]["Feature"]) == ("KBUG-007", "Notification Reliability")
    gaps = {g["requirement"] for g in requirement_gaps(conn, "RC-2026.10", "SET_B")}
    assert {k for k in gaps if CARDS[k]["State"] == "Done"
            and CARDS[k]["Feature"] == "Profile Modernization"} == {"KB-069"}


def test_board_state_is_kept_but_does_not_decide(conn):
    states = Counter(conn.execute(text("""SELECT r.source_payload->>'board_state' FROM requirement r
        JOIN project p ON p.id = r.project_id AND p.key = 'SET_B'""")).scalars())
    assert states == Counter(c["State"] for c in CARDS.values())
