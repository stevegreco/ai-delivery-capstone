"""W7-02 'done when', as tests: Set A loads through its adapter and config, coverage and
readiness run on it, and the reference project is the same with or without it.

Tests that rebuild or stage do it in a transaction that is rolled back.
Run: `uv run pytest`
"""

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


def config_with(tmp_path, old: str, new: str) -> Path:
    """set_a.toml with one change, written to a temporary file."""
    text_ = SET_A_CONFIG.read_text()
    assert old in text_
    path = tmp_path / "set_a.toml"
    path.write_text(text_.replace(old, new))
    return path


TYPOS = {
    "table": ('[tables.test_cases]', '[tables.test_case]', "not a canonical table"),
    "column": ('expected_result = "Expected Result"', 'expected_results = "Expected Result"',
               "not canonical columns"),
    "constant": ('constants = { link_type', 'constants = { link_typ', "not canonical columns"),
    "extra shadows canonical": ('extra = { jira_status = "Status" }',
                                'extra = { jira_status = "Status", title = "Summary" }',
                                "canonical or bookkeeping"),
    "extra shadows bookkeeping": ('extra = { jira_status = "Status" }',
                                  'extra = { jira_status = "Status", source_row = "Status" }',
                                  "canonical or bookkeeping"),
    "value map target": ('values.status = { Active = "ACTIVE" }',
                         'values.statuss = { Active = "ACTIVE" }', "not target columns"),
    "from file": ('[tables.test_cases]\nfrom = "tests"', '[tables.test_cases]\nfrom = "test"',
                  "not in \\[files\\]"),
}


@pytest.mark.parametrize("old, new, message", TYPOS.values(), ids=TYPOS.keys())
def test_config_typos_fail_when_loaded(tmp_path, old, new, message):
    with pytest.raises(ValueError, match=message):
        TabularAdapter(config_with(tmp_path, old, new))


def test_template_can_use_a_joined_column(tmp_path):
    """A template reads "{alias.Column}" as the joined column, not attribute access."""
    path = config_with(tmp_path, 'extra = { epic_id = "Parent", criticality = "scope.Criticality" }',
                       'extra = { epic_id = "Parent", criticality = "scope.Criticality" }\n'
                       'templates = { business_owner = "{scope.Release}/{Parent}" }')
    with rolled_back() as c:
        load_staging(c, TabularAdapter(path))
        owner = c.execute(text("""SELECT business_owner FROM staging.release_scope
                                  WHERE requirement_id = 'COM-106'""")).scalar_one()
    assert owner == "R24.11/COM-101"


def test_blank_join_key_matches_nothing():
    rows = {"links": [{"Source Key": "", "Target Key": "S-1"}]}
    join = [{"as": "blocks", "file": "links", "on": "Issue Key", "key": "Source Key",
             "required": False}]
    row = {"Issue Key": ""}
    assert TabularAdapter.join(row, join, rows)
    assert "blocks.Target Key" not in row
    assert not TabularAdapter.join({"Issue Key": ""}, [{**join[0], "required": True}], rows)


def test_xlsx_blank_rows_keep_row_numbers(tmp_path):
    """A blank row mid-sheet is skipped without shifting the rows below it; trailing blank
    rows are dropped; an empty sheet has no rows."""
    from openpyxl import Workbook

    from delivery_assurance.adapters.tabular import read_xlsx

    wb = Workbook()
    ws = wb.active
    for row in (["Test ID", "Title"], ["T-1", "a"], [None, None], ["T-3", "c"], [None, None]):
        ws.append(row)
    path = tmp_path / "t.xlsx"
    wb.save(path)
    header, rows = read_xlsx(path)
    assert header == ["Test ID", "Title"]
    assert [r["Test ID"] for r in rows] == ["T-1", "", "T-3"]   # T-3 stays data row 3

    adapter = TabularAdapter.__new__(TabularAdapter)
    mapped = adapter.map_rows({"from": "t", "columns": {"test_case_id": "Test ID"}},
                              {"t": rows}, file_id=1)
    assert [(m["source_row"], m["test_case_id"]) for m in mapped] == [(1, "T-1"), (3, "T-3")]

    empty = tmp_path / "empty.xlsx"
    Workbook().save(empty)
    assert read_xlsx(empty) == ([], [])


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


def test_golden_g007_picks_a_reference_release(conn):
    """Review of PR #56: with Set A loaded, R24.11 sorted first and G-007 errored."""
    from delivery_assurance.golden_scorers import Options, open_s1_release

    answer = open_s1_release(conn, None, Options(skip_llm=True))
    assert answer.state == "BLOCKED" and answer.detail.startswith("R26.")


def test_related_records_stay_in_their_project(conn):
    from delivery_assurance.web.items import related

    assert related(conn, "JTC-001", "TC", "SET_A") == [
        {"label": "Requirement (as filed)", "item": "COM-107"}]
    assert related(conn, "JTC-001", "TC", "REFERENCE") == []


# --- JSON, explode and distinct (W7-03) ----------------------------------------------

def bare_adapter() -> TabularAdapter:
    return TabularAdapter.__new__(TabularAdapter)


def test_json_lists_explode_into_numbered_rows(tmp_path):
    from delivery_assurance.adapters.tabular import read_json

    path = tmp_path / "s.json"
    path.write_text('[{"ref": "S-1", "points": 3, "hints": ["a", "b"]}, {"ref": "S-2", "points": null, "hints": []},'
                    ' {"ref": "S-3", "points": 1, "hints": ["c"]}]')
    rows = {"s": read_json(path)}
    spec = {"from": "s", "explode": "hints", "columns": {"criterion": "hints"},
            "templates": {"id": "{ref}-AC{hints.n}"}}
    assert [(m["source_row"], m["id"], m["criterion"]) for m in bare_adapter().map_rows(spec, rows, 1)] == [
        (1, "S-1-AC1", "a"), (2, "S-1-AC2", "b"), (3, "S-3-AC1", "c")]
    # Not exploded: one row per object, the list joined, numbers and null as text.
    plain = {"from": "s", "columns": {"p": "points", "h": "hints"}}
    assert [(m["p"], m["h"]) for m in bare_adapter().map_rows(plain, rows, 1)] == [
        ("3", "a; b"), ("", ""), ("1", "c")]


@pytest.mark.parametrize("content", ['{"a": 1}', '[1]', '[{"a": {"b": 1}}]', '[{"a": [["b"]]}]'])
def test_json_of_another_shape_is_refused(tmp_path, content):
    from delivery_assurance.adapters.tabular import read_json

    path = tmp_path / "s.json"
    path.write_text(content)
    with pytest.raises(ValueError, match="s.json"):
        read_json(path)


def test_distinct_keeps_the_first_row_and_refuses_disagreement():
    rows = {"r": [{"card": "K-1", "suite": "API", "owner": "x"}, {"card": "K-1", "suite": "UI", "owner": "x"},
                  {"card": "K-1", "suite": "API", "owner": "y"}]}
    spec = {"from": "r", "distinct": ["card", "suite"], "templates": {"id": "{card}/{suite}"}}
    assert [(m["source_row"], m["id"]) for m in bare_adapter().map_rows(spec, rows, 1)] == [
        (1, "K-1/API"), (2, "K-1/UI")]
    with pytest.raises(ValueError, match="rows 1 and 3"):
        bare_adapter().map_rows({**spec, "columns": {"owner": "owner"}}, rows, 1)


def test_a_missing_or_null_list_explodes_to_no_rows(tmp_path):
    from delivery_assurance.adapters.tabular import read_json

    path = tmp_path / "s.json"
    path.write_text('[{"ref": "S-1", "hints": null}, {"ref": "S-2"}, {"ref": "S-3", "hints": ["a"]}]')
    rows = bare_adapter().map_rows({"from": "s", "explode": "hints", "columns": {"ref": "ref"}},
                                   {"s": read_json(path)}, 1)
    assert [m["ref"] for m in rows] == ["S-3"]


@pytest.mark.parametrize("setting", [{"distinct": ["card"]}, {"templates": {"id": "TL-{card}"}}])
def test_a_missing_key_column_is_named(setting):
    with pytest.raises(ValueError, match="no column 'card'"):
        bare_adapter().map_rows({"from": "r", **setting}, {"r": [{"suite": "API"}]}, 1)


@pytest.mark.parametrize("old, new, message", [
    ("required = false", "requird = false", "unknown settings .*requird"),
    ("required = false", 'required = "false"', "required must be true or false"),
    ('key = "Source Key"\n', "", "missing settings .*key"),
    ('[tables.test_cases]\n', '[tables.test_cases]\ndistinct = "Test ID"\n', "distinct must be a list"),
    ('[tables.test_cases]\n', '[tables.test_cases]\ndistinct = []\n', "distinct must be a list"),
    ('[tables.test_cases]\n', '[tables.test_cases]\nexplode = ["Test ID"]\n', "explode must be one"),
])
def test_join_distinct_and_explode_settings_are_checked(tmp_path, old, new, message):
    with pytest.raises(ValueError, match=message):
        TabularAdapter(config_with(tmp_path, old, new))


def test_misspelled_setting_is_refused(tmp_path):
    with pytest.raises(ValueError, match="unknown settings"):
        TabularAdapter(config_with(tmp_path, '[tables.test_cases]\nfrom = "tests"',
                                   '[tables.test_cases]\nfrom = "tests"\ndistict = ["Test ID"]'))
