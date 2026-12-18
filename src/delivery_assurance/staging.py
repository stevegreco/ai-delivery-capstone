"""Staging: each project's source rows, as text, in staging.<canonical table>.

Every column is text, so nothing is rejected here. Validation runs on the
staging tables later (W2-02 option A). Each row keeps source_file_id and
source_row so any value can be traced back to its file and line. What goes in
staging is up to each project's adapter (W7-02, delivery_assurance.adapters).
"""

import csv
import hashlib
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from delivery_assurance.models import Base, IngestionRun, Project

REPO_ROOT = Path(__file__).resolve().parents[2]
LOADER_VERSION = "0.2.0"  # 0.2.0: adapters (W7-02)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def parked_schema(project_key: str) -> str:
    """Where a project's staging is kept once the next project needs `staging`."""
    return f"staging_{project_key.lower()}"


def reset(conn: Connection) -> None:
    """Drop every staging schema and recreate the core tables, empty."""
    for (schema,) in conn.execute(text(
            "SELECT schema_name FROM information_schema.schemata "
            "WHERE schema_name = 'staging' OR schema_name LIKE 'staging\\_%'")).all():
        conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    Base.metadata.drop_all(conn)
    Base.metadata.create_all(conn)


def start_run(conn: Connection, key: str, name: str, adapter: str) -> tuple[int, int]:
    """Add the project and its ingestion run, and an empty staging schema.
    Returns (project_id, run_id). finished_at is set once the whole rebuild is done."""
    session = Session(bind=conn)  # joins the caller's transaction; never commits itself
    project = Project(key=key, name=name)
    session.add(project)
    session.flush()  # assigns project.id
    run = IngestionRun(project_id=project.id, adapter=adapter,
                       loader_version=LOADER_VERSION, started_at=datetime.now(UTC))
    session.add(run)
    session.flush()
    conn.execute(text("CREATE SCHEMA staging"))
    return project.id, run.id


def load_staging(conn: Connection, adapter=None):
    """Reset, then stage one project (the reference one by default), inside the caller's
    transaction. Returns (project_id, run_id, Staged). Used by tests and checks' __main__."""
    from delivery_assurance.adapters.reference import ReferenceAdapter

    adapter = adapter or ReferenceAdapter()
    reset(conn)
    project_id, run_id = start_run(conn, adapter.key, adapter.name, adapter.kind)
    staged = adapter.stage(Session(bind=conn), run_id)
    return project_id, run_id, staged
