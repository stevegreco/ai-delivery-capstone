"""Defects that people marked as fixed in the app (W8-30, ADR 0017): table defect_log.

    FIX     a person says the defect is fixed, in which build, and how they checked. It becomes FIXED.
    REOPEN  that was wrong. The defect goes back to the status its source file gives.

Append-only, and on UsageBase, so rebuild-db never drops it. materialize() applies it to the core table,
as test_log does, so every rule and page reads one status. The source files never change.

A fix is a claim by the person named: the app has no sign-in and checks no build. The evaluation must not
depend on such claims, so it reads the defects through as_filed(). No LLM.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from sqlalchemy import CheckConstraint, Connection, DateTime, Text, func, insert, inspect, text
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.llm.usage import UsageBase

PROJECTS = ("REFERENCE", "DEMO")
ACTIONS = ("FIX", "REOPEN")
OPEN = ("OPEN", "IN_PROGRESS")      # the statuses the readiness rules count


class DefectLog(UsageBase):
    __tablename__ = "defect_log"
    __table_args__ = (
        CheckConstraint("action IN ('FIX', 'REOPEN')", name="action"),
        CheckConstraint("btrim(person) <> ''", name="has_person"),
        CheckConstraint("btrim(note) <> ''", name="has_note"),
        CheckConstraint("action <> 'FIX' OR btrim(coalesce(build, '')) <> ''", name="fix_has_build"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    project: Mapped[str] = mapped_column(Text)
    defect: Mapped[str] = mapped_column(Text)        # external ID, so a data reload keeps it
    action: Mapped[str] = mapped_column(Text)
    build: Mapped[str | None] = mapped_column(Text)
    person: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text)          # how the fix was checked, or why it is open again


class DefectLogError(ValueError):
    pass


def history(conn: Connection, project: str, defect: str) -> list[dict]:
    """Every entry for one defect, oldest first. No table yet means nothing was recorded."""
    if not inspect(conn).has_table("defect_log"):
        return []
    return [dict(r) for r in conn.execute(text(
        "SELECT * FROM defect_log WHERE project = :project AND defect = :defect ORDER BY id"),
        {"project": project, "defect": defect}).mappings()]


# The latest entry decides. A defect its source has closed since is left alone.
FIXED = """
    WITH latest AS (
        SELECT DISTINCT ON (l.project, l.defect) p.id AS project_id, l.defect, l.action
        FROM defect_log l JOIN project p ON p.key = l.project ORDER BY l.project, l.defect, l.id DESC)
    UPDATE defect d SET status = 'FIXED' FROM latest
    WHERE d.project_id = latest.project_id AND d.external_id = latest.defect
      AND latest.action = 'FIX' AND d.status IN ('OPEN', 'IN_PROGRESS')"""


def materialize(conn: Connection) -> None:
    """Apply the fixes to the core table. Running it twice changes nothing. After a rebuild a reopened
    defect already has its source's status, so only `record` has to put that back."""
    if inspect(conn).has_table("defect_log"):
        conn.execute(text(FIXED))


def record(conn: Connection, project: str, defect: str, action: str, *, person: str, note: str,
           build: str | None = None, seen: int | None = None) -> int:
    """Write one entry and apply it. `seen` is the latest entry the person saw (0 for none), so an old
    page can't record; None skips that check."""
    if project not in PROJECTS:
        raise DefectLogError(f"defects can be marked as fixed in {', '.join(PROJECTS)} only")
    if action not in ACTIONS:
        raise DefectLogError(f"action must be one of {', '.join(ACTIONS)}")
    if not person.strip():
        raise DefectLogError("your name is needed, because it goes on record")
    if not note.strip():
        raise DefectLogError("say how the fix was checked" if action == "FIX" else "a reason is needed")
    if action == "FIX" and not (build or "").strip():
        raise DefectLogError("the build that has the fix is needed")
    # Two clicks at once: the second waits here, then finds that the page it came from is out of date.
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"defect-log {project} {defect}"})
    UsageBase.metadata.create_all(conn, tables=[DefectLog.__table__], checkfirst=True)
    status = conn.execute(text("""
        SELECT d.status FROM defect d JOIN project p ON p.id = d.project_id AND p.key = :project
        WHERE d.external_id = :defect"""), {"project": project, "defect": defect}).scalar()
    if status is None:
        raise DefectLogError(f"there is no defect {defect} in {project}")
    entries = history(conn, project, defect)
    if seen is not None and seen != (entries[-1]["id"] if entries else 0):
        raise DefectLogError(f"something was recorded for {defect} after you opened the page, so look again first")
    if action == "FIX" and status not in OPEN:
        raise DefectLogError(f"{defect} isn't open")
    if action == "REOPEN" and not (entries and entries[-1]["action"] == "FIX"):
        raise DefectLogError(f"{defect} wasn't marked as fixed here, so there is nothing to undo")
    entry = conn.execute(insert(DefectLog).values(
        project=project, defect=defect, action=action, person=person.strip(), note=note.strip(),
        build=build.strip() if action == "FIX" else None).returning(DefectLog.id)).scalar_one()
    if action == "REOPEN":
        conn.execute(text("""
            UPDATE defect d SET status = d.source_payload ->> 'status' FROM project p
            WHERE p.id = d.project_id AND p.key = :project AND d.external_id = :defect"""),
            {"project": project, "defect": defect})
    materialize(conn)
    return entry


@contextmanager
def as_filed(conn: Connection) -> Iterator[None]:
    """Inside, this connection reads every defect with the status its source file gives, so an evaluation
    scores the system and not what people clicked. It never commits, so nobody else sees the difference.
    (A temporary view over the table looked cleaner, but a statement prepared earlier went on reading the
    real table, and the score was wrong without an error.)"""
    if not inspect(conn).has_table("defect_log"):
        yield
        return
    # model-eval runs scenarios side by side. They take turns here, or two could wait for each other's rows.
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('defects as filed'))"))
    conn.execute(text("""
        UPDATE defect d SET status = d.source_payload ->> 'status' FROM project p
        WHERE p.id = d.project_id AND d.status = 'FIXED' AND d.source_payload ->> 'status' <> 'FIXED'
          AND EXISTS (SELECT 1 FROM defect_log l WHERE l.project = p.key AND l.defect = d.external_id)"""))
    try:
        yield
    finally:
        materialize(conn)
