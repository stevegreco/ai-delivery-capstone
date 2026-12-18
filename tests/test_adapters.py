"""W7-02 'done when', as tests: Set A loads through its adapter and config, coverage and
readiness run on it, and the reference project is the same with or without it.

Tests that rebuild or stage do it in a transaction that is rolled back.
Run: `uv run pytest`
"""

import tomllib
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from delivery_assurance import adapters, rebuild as rebuild_module
from delivery_assurance.adapters.contract import CANONICAL, write_staging
from delivery_assurance.adapters.tabular import TabularAdapter
from delivery_assurance.checks import run_checks
from delivery_assurance.db import get_engine
from delivery_assurance.promote import STEPS
from delivery_assurance.readiness import assess
from delivery_assurance.staging import load_staging
from delivery_assurance.traceability import requirement_gaps

SET_A_CONFIG = Path(adapters.__file__).parent / "set_a.toml"


@contextmanager
def rolled_back():
    with get_engine().connect() as conn:
        tx = conn.begin()
        try:
            yield conn
        finally:
            tx.rollback()


@pytest.fixture(scope="module")
def rebuilt():
    """One committed rebuild for the read-only tests (as test_rebuild.py does)."""
    with get_engine().begin() as c:
        rebuild_module.rebuild(c)


@pytest.fixture
def conn(rebuilt):
    """A connection per test, closed after it: an open one would hold locks that make the
    rolled-back rebuilds in other tests wait forever."""
    with get_engine().connect() as c:
        yield c


def one(conn, sql: str, **params):
    return conn.execute(text(sql), params).one()


def reference_fingerprint(conn) -> dict:
    """Every REFERENCE core row, all columns, ids included."""
    pid = conn.execute(text("SELECT id FROM project WHERE key = 'REFERENCE'")).scalar_one()
    out = {}
    for core in ["release"] + [c for c, _, _ in STEPS]:
        in_project = ("release_id IN (SELECT id FROM release WHERE project_id = :p)"
                      if core == "release_scope" else "project_id = :p")
        out[core] = conn.execute(text(
            f"SELECT count(*), md5(coalesce(string_agg(to_jsonb(x)::text, '|' ORDER BY id), ''))"
            f" FROM {core} x WHERE {in_project}"), {"p": pid}).one()
    return out


def test_reference_is_the_same_with_or_without_set_a(monkeypatch):
    with rolled_back() as c:
        rebuild_module.rebuild(c)
        with_set_a = reference_fingerprint(c)
    monkeypatch.setattr(rebuild_module, "ADAPTERS", [adapters.ReferenceAdapter()])
    with rolled_back() as c:
        rebuild_module.rebuild(c)
        alone = reference_fingerprint(c)
    assert with_set_a == alone


def test_set_a_loads_clean(conn):
    run_id = one(conn, """SELECT r.id FROM ingestion_run r JOIN project p
                          ON p.id = r.project_id WHERE p.key = 'SET_A'""")[0]
    assert one(conn, "SELECT count(*) FROM dq_issue WHERE ingestion_run_id = :r", r=run_id)[0] == 0
    counts = {t: one(conn, f"""SELECT count(*) FROM {t} x JOIN project p ON p.id = x.project_id
                               WHERE p.key = 'SET_A'""")[0]
              for t in ("requirement", "test_case", "trace_link", "defect", "test_execution")}
    assert counts == {"requirement": 45, "test_case": 45, "trace_link": 45, "defect": 10,
                      "test_execution": 0}


def test_set_a_value_maps(conn):
    def req(key):
        return one(conn, """SELECT r.priority, rs.release_blocking FROM requirement r
            JOIN project p ON p.id = r.project_id AND p.key = 'SET_A'
            JOIN release_scope rs ON rs.requirement_id = r.id WHERE r.external_id = :k""", k=key)

    assert tuple(req("COM-148")) == ("P0", False)   # Highest, in a P1 epic
    assert tuple(req("COM-146")) == ("P1", True)    # High, in a P0 epic
    assert tuple(req("COM-150")) == ("P2", False)   # Medium, in a P1 epic

    def defect(key):
        return one(conn, """SELECT d.severity, d.status, r.external_id FROM defect d
            JOIN project p ON p.id = d.project_id AND p.key = 'SET_A'
            LEFT JOIN requirement r ON r.id = d.requirement_id WHERE d.external_id = :k""", k=key)

    assert tuple(defect("COM-151")) == ("S1", "OPEN", "COM-106")
    assert tuple(defect("COM-152")) == ("S2", "IN_PROGRESS", "COM-107")
    assert tuple(defect("COM-153")) == ("S3", "FIXED", "COM-108")   # Done is FIXED, not CLOSED


def test_set_a_keeps_jira_values_in_source_payload(conn):
    payload = one(conn, """SELECT r.source_payload FROM requirement r JOIN project p
        ON p.id = r.project_id AND p.key = 'SET_A' WHERE r.external_id = 'COM-148'""")[0]
    assert payload["jira_status"] == "To Do" and payload["priority"] == "P0"


def test_set_a_coverage_and_readiness(conn):
    gaps = {r["requirement"] for r in requirement_gaps(conn, "R24.11", "SET_A")}
    assert gaps == {"COM-146", "COM-147", "COM-148", "COM-149", "COM-150"}

    result = assess(conn, "R24.11", "SET_A")
    assert result.decision == "BLOCKED"
    rules = {}
    for r in result.reasons:
        rules[r["rule"]] = rules.get(r["rule"], 0) + 1
    assert rules == {"OPEN_S1_DEFECT": 4, "OPEN_S2_DEFECT": 3, "UNCOVERED_P0": 1,
                     "UNCOVERED_RELEASE_BLOCKING": 2, "UNCOVERED_P1": 1,
                     "LATEST_RUN_NOT_RUN": 30}


def test_projects_do_not_see_each_other(conn):
    with pytest.raises(ValueError):
        assess(conn, "R24.11")            # REFERENCE has no R24.11
    with pytest.raises(ValueError):
        assess(conn, "R26.10", "SET_A")   # SET_A has no R26.10


def test_unmapped_value_is_reported_not_guessed(tmp_path):
    """Drop 'Highest' from the priority map: those Stories reach the invalid_enum check."""
    config = SET_A_CONFIG.read_text().replace(
        'values.priority = { Highest = "P0", High = "P1", Medium = "P2" }',
        'values.priority = { High = "P1", Medium = "P2" }')
    assert config != SET_A_CONFIG.read_text()
    path = tmp_path / "set_a.toml"
    path.write_text(config)
    with rolled_back() as c:
        _, run_id, _ = load_staging(c, TabularAdapter(path))
        run_checks(c, run_id)
        bad = c.execute(text("""SELECT external_id, value FROM dq_issue
            WHERE ingestion_run_id = :r AND check_name = 'invalid_enum'
              AND table_name = 'requirements'"""), {"r": run_id}).all()
    assert len(bad) == 15 and {v for _, v in bad} == {"Highest"}


def test_tables_the_config_omits_are_staged_empty():
    with rolled_back() as c:
        _, _, staged = load_staging(c, TabularAdapter(SET_A_CONFIG))
        for table in CANONICAL:
            n = c.execute(text(f'SELECT count(*) FROM staging."{table}"')).scalar_one()
            assert (n > 0) == (table in staged.supplied), table
    assert set(staged.not_supplied) == {"acceptance_criteria", "api_endpoints",
                                        "document_registry", "requirement_changes",
                                        "test_executions", "user_stories"}
    assert staged.unmapped_files == ["api_contract.json", "feature_requirements.pdf"]


def test_config_tables_must_be_canonical(tmp_path):
    config = tomllib.loads(SET_A_CONFIG.read_text())
    path = tmp_path / "bad.toml"
    path.write_text(SET_A_CONFIG.read_text() + '\n[tables.epics]\nfrom = "issues"\n')
    assert "epics" not in config["tables"]
    with rolled_back() as c, pytest.raises(ValueError, match="not canonical"):
        load_staging(c, TabularAdapter(path))


def test_source_row_must_be_unique_within_a_table():
    rows = [{"source_file_id": 1, "source_row": 1}, {"source_file_id": 1, "source_row": 1}]
    with rolled_back() as c:
        c.execute(text("CREATE SCHEMA IF NOT EXISTS staging"))
        with pytest.raises(ValueError, match="unique"):
            write_staging(Session(bind=c), "user_stories", rows)


def test_join_must_be_many_to_one():
    rows = {"links": [{"Source Key": "B-1", "Target Key": "S-1"},
                      {"Source Key": "B-1", "Target Key": "S-2"}]}
    join = [{"as": "blocks", "file": "links", "on": "Issue Key", "key": "Source Key"}]
    with pytest.raises(ValueError, match="many-to-one"):
        TabularAdapter.join({"Issue Key": "B-1"}, join, rows)
