"""Data-quality checks on the staging tables (W2-02).

Each check is one SQL query that returns the rows breaking a rule, with these
columns: table_name, source_row, external_id, column_name, value, message.
No rows returned = check passed. The runner stores results in dq_issue.
Run after the staging load: `uv run python -m delivery_assurance.checks`
"""

from dataclasses import dataclass

from sqlalchemy import Connection, text

from delivery_assurance.db import get_engine
from delivery_assurance.models import ALLOWED, APP_ONLY

# The ID of each staging table: (label shown in reports, SQL expression).
# release_scope has no ID column, so its key is the pair, e.g. R26.10/REQ-001.
KEYS = {
    "acceptance_criteria": ("acceptance_criterion_id", "acceptance_criterion_id"),
    "api_endpoints": ("endpoint_id", "endpoint_id"),
    "defects": ("defect_id", "defect_id"),
    "document_registry": ("document_id", "document_id"),
    "release_scope": ("release+requirement_id", "release || '/' || requirement_id"),
    "requirement_changes": ("change_id", "change_id"),
    "requirements": ("requirement_id", "requirement_id"),
    "test_cases": ("test_case_id", "test_case_id"),
    "test_executions": ("execution_id", "execution_id"),
    "traceability_links": ("link_id", "link_id"),
    "user_stories": ("story_id", "story_id"),
}


# Columns that are NOT NULL in core (models.py), by staging table and staging
# column name. Keep in step with models.py; supporting tables arrive in piece 8.
REQUIRED = {
    "requirements": ["requirement_id", "title", "priority", "status", "approval_status"],
    "acceptance_criteria": ["acceptance_criterion_id", "requirement_id", "criterion", "status"],
    "test_cases": ["test_case_id", "requirement_id", "title", "status"],
    "traceability_links": ["link_id", "requirement_id", "test_case_id", "link_type", "status"],
    "test_executions": ["execution_id", "test_case_id", "release", "outcome"],
    "defects": ["defect_id", "release", "severity", "status", "summary"],
    "release_scope": ["release", "requirement_id", "in_scope", "release_blocking"],
    "document_registry": ["document_id", "file_name", "status"],
    "api_endpoints": ["endpoint_id", "path", "method"],
    "user_stories": ["story_id", "requirement_id", "story", "status"],
    "requirement_changes": ["change_id", "change_type", "target_release", "status"],
}

# Core table -> staging table (enum and required columns keep their names).
STAGING_OF = {
    "requirement": "requirements", "acceptance_criterion": "acceptance_criteria",
    "test_case": "test_cases", "trace_link": "traceability_links",
    "test_execution": "test_executions", "defect": "defects",
    "source_document": "document_registry", "api_endpoint": "api_endpoints",
    "user_story": "user_stories", "requirement_change": "requirement_changes",
}
YES_NO = {"release_scope": ["in_scope", "release_blocking"],  # become booleans in core
          "api_endpoints": ["idempotency_required"]}

# Columns that must convert to a Postgres type. executed_at has no time zone in
# the source; the loader treats it as UTC (see docs/notes/data-profile.md).
CONVERTIBLE = {
    ("requirements", "effective_date"): "date",
    ("test_executions", "executed_at"): "timestamp",
    ("test_executions", "duration_seconds"): "integer",
    ("document_registry", "effective_date"): "date",
    ("user_stories", "story_points"): "integer",
    ("requirement_changes", "requested_date"): "date",
}

# References between staging tables: (table, column, target table, target column,
# severity). A dangling required reference keeps the row out of core (ERROR).
# WARNING rows are loaded anyway with the reference emptied: dropping them would
# make readiness look better than it is.
REFERENCES = [
    ("acceptance_criteria", "requirement_id", "requirements", "requirement_id", "ERROR"),
    ("test_cases", "requirement_id", "requirements", "requirement_id", "ERROR"),
    ("traceability_links", "requirement_id", "requirements", "requirement_id", "ERROR"),
    ("traceability_links", "acceptance_criterion_id",
     "acceptance_criteria", "acceptance_criterion_id", "ERROR"),
    ("traceability_links", "test_case_id", "test_cases", "test_case_id", "ERROR"),
    ("test_executions", "test_case_id", "test_cases", "test_case_id", "ERROR"),
    ("release_scope", "requirement_id", "requirements", "requirement_id", "ERROR"),
    ("defects", "test_case_id", "test_cases", "test_case_id", "WARNING"),
    ("defects", "requirement_id", "requirements", "requirement_id", "WARNING"),
    # A requirement is never dropped for a bad document pointer: losing it would
    # also lose its coverage gaps.
    ("requirements", "source_document_id", "document_registry", "document_id", "WARNING"),
    ("user_stories", "requirement_id", "requirements", "requirement_id", "ERROR"),
    # A change is never dropped: hidden changes would hide stale tests (W6).
    ("requirement_changes", "requirement_id", "requirements", "requirement_id", "WARNING"),
]

# Two paths to the same requirement that should agree: (table, via column,
# other table, other key). E.g. a link's requirement_id should match the
# requirement_id of the test it links. Both rows are valid on their own, so
# disagreement is reported, not rejected (ADR 0002).
CONSISTENCY = [
    ("traceability_links", "test_case_id", "test_cases", "test_case_id"),
    ("traceability_links", "acceptance_criterion_id", "acceptance_criteria",
     "acceptance_criterion_id"),
    ("defects", "test_case_id", "test_cases", "test_case_id"),
]

@dataclass
class Check:
    name: str
    severity: str  # ERROR or WARNING
    sql: str


def duplicate_id_checks() -> list[Check]:
    """Every row whose ID appears more than once. All copies are flagged,
    because nothing tells us which copy is the right one."""
    return [Check("duplicate_id", "ERROR", f"""
        SELECT '{table}' AS table_name, source_row, key AS external_id,
               '{label}' AS column_name, key AS value,
               'ID appears ' || n || ' times' AS message
        FROM (SELECT source_row, {key} AS key,
                     count(*) OVER (PARTITION BY {key}) AS n
              FROM staging."{table}") s
        WHERE n > 1""") for table, (label, key) in KEYS.items()]


def missing_required_checks() -> list[Check]:
    """Rows where a required column is NULL or blank ('' is how CSV shows empty)."""
    return [Check("missing_required", "ERROR", f"""
        SELECT '{table}' AS table_name, source_row, {KEYS[table][1]} AS external_id,
               '{column}' AS column_name, "{column}" AS value,
               'required field is blank' AS message
        FROM staging."{table}"
        WHERE coalesce(trim("{column}"), '') = ''""")
        for table, columns in REQUIRED.items() for column in columns]


def undated_run_checks() -> list[Check]:
    """Runs with no date. They load (W7-03 D5), but nothing can show whether such a run is
    recent, so each one is reported instead of passing silently."""
    return [Check("undated_run", "WARNING", """
        SELECT 'test_executions' AS table_name, source_row, execution_id AS external_id,
               'executed_at' AS column_name, executed_at AS value,
               'run has no date; loaded undated' AS message
        FROM staging.test_executions
        WHERE coalesce(trim(executed_at), '') = ''""")]


def bad_value_query(table: str, column: str, condition: str, message: str) -> str:
    """Shared shape: non-blank values in table.column for which condition is true."""
    return f"""
        SELECT '{table}' AS table_name, source_row, {KEYS[table][1]} AS external_id,
               '{column}' AS column_name, "{column}" AS value, {message} AS message
        FROM staging."{table}"
        WHERE coalesce(trim("{column}"), '') <> '' AND {condition}"""


def invalid_enum_checks() -> list[Check]:
    """Values outside the agreed list. Near misses (p0, 'APPROVED ') count too:
    mapping source values is the adapter's job, not something core guesses."""
    lists = [(STAGING_OF[t], col, [v for v in vals if v not in APP_ONLY.get((t, col), ())]) for t, cols in ALLOWED.items() if t in STAGING_OF
             for col, vals in cols.items()]
    lists += [(t, col, ("YES", "NO")) for t, cols in YES_NO.items() for col in cols]
    checks = []
    for table, column, values in lists:
        listed = ", ".join(f"'{v}'" for v in values)
        checks.append(Check("invalid_enum", "ERROR", bad_value_query(
            table, column, f'"{column}" NOT IN ({listed})',
            f"'not one of: {', '.join(values)}'")))
    return checks


def unconvertible_checks() -> list[Check]:
    """Values Postgres cannot read as the core type, e.g. 2026-02-30 as a date."""
    return [Check("unconvertible", "ERROR", bad_value_query(
        table, column, f"""NOT pg_input_is_valid("{column}", '{pg_type}')""",
        f"'not a valid {pg_type}'"))
        for (table, column), pg_type in CONVERTIBLE.items()]


def dangling_reference_checks() -> list[Check]:
    """IDs that are not in the target file at all. Rows whose target exists but
    is itself rejected are caught when promoting in dependency order (piece 6)."""
    checks = []
    for table, column, target, target_col, severity in REFERENCES:
        effect = "row kept out of core" if severity == "ERROR" else "loaded with this reference empty"
        condition = f"""NOT EXISTS (SELECT 1 FROM staging."{target}" t
                                 WHERE t."{target_col}" = staging."{table}"."{column}")"""
        checks.append(Check("dangling_reference", severity, bad_value_query(
            table, column, condition, f"'not found in {target}; {effect}'")))
    return checks


def requirement_mismatch_checks() -> list[Check]:
    """Rows whose requirement_id differs from the one reached through another row."""
    return [Check("requirement_mismatch", "WARNING", f"""
        SELECT '{table}' AS table_name, s.source_row, s.{KEYS[table][1]} AS external_id,
               'requirement_id' AS column_name, s.requirement_id AS value,
               '{other}.' || o.{other_key} || ' belongs to ' || o.requirement_id AS message
        FROM staging."{table}" s
        JOIN staging."{other}" o ON o."{other_key}" = s."{via}"
        WHERE s.requirement_id <> o.requirement_id""")
        for table, via, other, other_key in CONSISTENCY]


def all_checks() -> list[Check]:
    return (duplicate_id_checks() + missing_required_checks()
            + undated_run_checks()
            + invalid_enum_checks() + unconvertible_checks()
            + dangling_reference_checks() + requirement_mismatch_checks())


def run_checks(conn: Connection, run_id: int) -> None:
    """Run every check on what is in staging now, and store the findings under run_id.

    The run is named, not taken as the latest one: rebuild-db loads several projects
    (W7-02), and each project's findings belong to its own run.
    """
    conn.execute(text("DELETE FROM dq_issue WHERE ingestion_run_id = :r"), {"r": run_id})
    for check in all_checks():
        conn.execute(text(f"""
            INSERT INTO dq_issue (ingestion_run_id, check_name, severity, table_name,
                                  source_row, external_id, column_name, value, message)
            SELECT :run_id, :name, :severity, q.* FROM ({check.sql}) q"""),
            {"run_id": run_id, "name": check.name, "severity": check.severity})


def print_summary(conn: Connection, run_id: int) -> None:
    rows = conn.execute(text("""
        SELECT check_name, severity, table_name, count(*) FROM dq_issue
        WHERE ingestion_run_id = :r GROUP BY 1, 2, 3 ORDER BY 2, 1, 3"""), {"r": run_id}).all()
    print(f"{len(all_checks())} check queries run; " + (f"{sum(r[3] for r in rows)} issue(s):" if rows else "no issues."))
    for name, severity, table, n in rows:
        print(f"  {severity:<8}{name:<22}{table:<22}{n:>5}")


if __name__ == "__main__":
    # Stages the reference project and checks it, then rolls back: the database is untouched.
    from delivery_assurance.staging import load_staging

    with get_engine().connect() as conn:
        with conn.begin() as tx:
            _, run_id, _ = load_staging(conn)
            run_checks(conn, run_id)
            print_summary(conn, run_id)
            tx.rollback()
