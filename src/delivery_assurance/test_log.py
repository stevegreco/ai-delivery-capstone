"""What people did with tests outside the source files (W8-27, ADR 0015): table test_log.

    RESULT  a person ran the test and says how it went. Becomes a test_execution row.
    RETIRE  the test checks something that no longer holds. It becomes RETIRED and stops counting.
    KEEP    the test still holds and only needs a new run. Also undoes a RETIRE.

Append-only, and on UsageBase, so rebuild-db never drops it. materialize() copies it into the core
tables, as review_graph does for approvals, so every rule and page reads one set of tables.

A result is a claim by the person named: the app has no sign-in and ran nothing. The mock runner's
replays are never written here (ADR 0013). No LLM.
"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Connection, Date, DateTime, Text, func, insert, inspect, text
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.llm.usage import UsageBase

# Where people may record (ADR 0015 B2). The reference project's numbers are the evaluation's answer key.
PROJECTS = ("DEMO",)
ACTIONS = ("RESULT", "RETIRE", "KEEP")
OUTCOMES = ("PASS", "FAIL", "BLOCKED")


class TestLog(UsageBase):
    __test__ = False  # not a pytest test class, despite the name
    __tablename__ = "test_log"
    __table_args__ = (
        CheckConstraint("action IN ('RESULT', 'RETIRE', 'KEEP')", name="action"),
        CheckConstraint("btrim(person) <> ''", name="has_person"),
        CheckConstraint("btrim(note) <> ''", name="has_note"),
        CheckConstraint("(action = 'RESULT') = (outcome IS NOT NULL AND ran_on IS NOT NULL "
                        "AND btrim(coalesce(build, '')) <> '')", name="result_is_complete"),
        CheckConstraint("outcome IN ('PASS', 'FAIL', 'BLOCKED')", name="outcome"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    project: Mapped[str] = mapped_column(Text)
    release: Mapped[str] = mapped_column(Text)       # external IDs, so a data reload keeps them
    test: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(Text)
    build: Mapped[str | None] = mapped_column(Text)
    ran_on: Mapped[date | None] = mapped_column(Date)
    person: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text)          # the evidence for a result, the reason otherwise


class TestLogError(ValueError):
    __test__ = False


def history(conn: Connection, project: str) -> list[dict]:
    """Every entry, oldest first. No table yet means nothing was recorded."""
    if not inspect(conn).has_table("test_log"):
        return []
    return [dict(r) for r in conn.execute(text("SELECT * FROM test_log WHERE project = :project ORDER BY id"),
                                          {"project": project}).mappings()]


def last_entries(conn: Connection, project: str) -> dict[str, int]:
    """Test ID -> its latest entry. A form sends it back, so an old page can't record twice."""
    return {r["test"]: r["id"] for r in history(conn, project)}


# A run keeps the day it was made on, with the time of recording so that two on one day stay in order.
RESULTS = """
    INSERT INTO test_execution (project_id, external_id, test_case_id, release_id, environment,
        executed_at, outcome, build_id, evidence_uri, recorded_by, test_log_id)
    SELECT p.id, 'EX-H' || lpad(l.id::text, 4, '0'), t.id, rel.id, NULL,
           (l.ran_on + l.recorded_at::time)::timestamptz, l.outcome, l.build, l.note, l.person, l.id
    FROM test_log l
    JOIN project p ON p.key = l.project
    JOIN test_case t ON t.project_id = p.id AND t.external_id = l.test
    JOIN release rel ON rel.project_id = p.id AND rel.external_id = l.release
    WHERE l.action = 'RESULT' AND NOT EXISTS (SELECT 1 FROM test_execution x WHERE x.test_log_id = l.id)
    ORDER BY l.id"""

# The latest of RETIRE and KEEP decides. KEEP never makes a test active that wasn't retired.
STATUS = """
    WITH latest AS (
        SELECT DISTINCT ON (l.project, l.test) p.id AS project_id, l.test, l.action
        FROM test_log l JOIN project p ON p.key = l.project
        WHERE l.action IN ('RETIRE', 'KEEP') ORDER BY l.project, l.test, l.id DESC)
    UPDATE test_case t SET status = CASE latest.action WHEN 'RETIRE' THEN 'RETIRED' ELSE 'ACTIVE' END
    FROM latest
    WHERE t.project_id = latest.project_id AND t.external_id = latest.test
      AND t.status = CASE latest.action WHEN 'RETIRE' THEN 'ACTIVE' ELSE 'RETIRED' END"""


def materialize(conn: Connection) -> None:
    """Copy what isn't in the core tables yet. Running it twice changes nothing."""
    if inspect(conn).has_table("test_log"):
        conn.execute(text(RESULTS))
        conn.execute(text(STATUS))


def record(conn: Connection, project: str, release: str, test: str, action: str, *, person: str, note: str,
           outcome: str | None = None, build: str | None = None, ran_on: date | None = None,
           seen: int | None = None) -> int:
    """Write one entry and apply it. Refuses anything that isn't a complete, current statement about a
    test of this release. `seen` is the latest entry the person saw (0 for none); None skips that check."""
    if project not in PROJECTS:
        raise TestLogError(f"test results and retirements can be recorded in {', '.join(PROJECTS)} only")
    if action not in ACTIONS:
        raise TestLogError(f"action must be one of {', '.join(ACTIONS)}")
    if not person.strip():
        raise TestLogError("your name is needed, because it goes on record")
    if not note.strip():
        raise TestLogError("say what shows the result" if action == "RESULT" else "a reason is needed")
    # Two clicks at once: the second waits here, then finds that the page it came from is out of date.
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"test-log {project} {test}"})
    UsageBase.metadata.create_all(conn, tables=[TestLog.__table__], checkfirst=True)
    status = conn.execute(text("""
        SELECT t.status FROM test_case t JOIN project p ON p.id = t.project_id AND p.key = :project
        WHERE t.external_id = :test AND EXISTS (
            SELECT 1 FROM trace_link l JOIN release_scope rs ON rs.requirement_id = l.requirement_id AND rs.in_scope
            JOIN release rel ON rel.id = rs.release_id AND rel.external_id = :release
            WHERE l.test_case_id = t.id AND l.status = 'ACTIVE')"""),
        {"project": project, "test": test, "release": release}).scalar()
    if status is None:
        raise TestLogError(f"{test} isn't a test of anything in {release}")
    if seen is not None and seen != last_entries(conn, project).get(test, 0):
        raise TestLogError(f"something was recorded for {test} after you opened the page, so look again first")
    if action != "KEEP" and status != "ACTIVE":
        raise TestLogError(f"{test} isn't an active test")
    if action == "KEEP" and status not in ("ACTIVE", "RETIRED"):
        raise TestLogError(f"{test} was never active, so there is nothing to keep")
    result = {}
    if action == "RESULT":
        if outcome not in OUTCOMES:
            raise TestLogError("choose whether it passed, failed or was blocked")
        if not (build or "").strip():
            raise TestLogError("the build that was tested is needed")
        if ran_on is None:
            raise TestLogError("the day it ran is needed")
        if ran_on > date.today():
            raise TestLogError("a test can't have run in the future")
        result = {"outcome": outcome, "build": build.strip(), "ran_on": ran_on}
    entry = conn.execute(insert(TestLog).values(
        project=project, release=release, test=test, action=action, person=person.strip(), note=note.strip(),
        **result).returning(TestLog.id)).scalar_one()
    materialize(conn)
    return entry
