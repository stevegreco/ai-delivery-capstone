"""The adapter contract (W7-02, ADR 0011 decision 1: canonical staging).

An adapter turns one source project's files into the canonical staging tables:
staging.<table> with the columns of the reference CSVs, every value as text, and
source_file_id + source_row on each row so any value traces back to its file and
line. The data-quality checks and promotion then run unchanged on every project.

Rules every adapter keeps:
  - it creates every canonical table, an empty one for data the source doesn't
    supply, because the checks and promotion read all of them;
  - it maps source values to the model's values, and leaves any value it can't map
    as it was, so the invalid_enum check reports it (core never guesses);
  - source_row is unique within a staging table, because data-quality issues and
    the parent_rejected check find a row by (table, source_row).
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from sqlalchemy import Column, Integer, MetaData, Table, Text
from sqlalchemy.orm import Session

from delivery_assurance.models import SourceFile
from delivery_assurance.staging import REPO_ROOT, sha256_of

# The canonical staging tables and their columns: the reference CSV headers, in order.
CANONICAL: dict[str, list[str]] = {
    "acceptance_criteria": ["acceptance_criterion_id", "requirement_id", "criterion",
                            "criterion_type", "status"],
    "api_endpoints": ["endpoint_id", "path", "method", "domain", "purpose", "response_codes",
                      "authentication", "idempotency_required"],
    "defects": ["defect_id", "test_case_id", "requirement_id", "release", "severity", "status",
                "summary", "detected_in_build", "owner_team"],
    "document_registry": ["document_id", "file_name", "document_type", "domain", "version",
                          "status", "effective_date", "classification"],
    "release_scope": ["release", "requirement_id", "in_scope", "release_blocking",
                      "business_owner"],
    "requirement_changes": ["change_id", "requirement_id", "change_type", "change_description",
                            "requested_date", "target_release", "status", "requestor"],
    "requirements": ["requirement_id", "epic_id", "domain", "title", "description",
                     "requirement_type", "priority", "source_document_id", "source_section",
                     "status", "release", "owner", "version", "effective_date",
                     "approval_status"],
    "test_cases": ["test_case_id", "requirement_id", "domain", "title", "test_type",
                   "preconditions", "steps", "expected_result", "automation_status", "status",
                   "owner"],
    "test_executions": ["execution_id", "test_case_id", "release", "environment", "executed_at",
                        "outcome", "duration_seconds", "build_id", "evidence_uri"],
    "traceability_links": ["link_id", "requirement_id", "acceptance_criterion_id",
                           "test_case_id", "link_type", "status"],
    "user_stories": ["story_id", "requirement_id", "epic_id", "story", "sprint", "story_points",
                     "status"],
}


@dataclass
class Staged:
    """What an adapter staged: the tables it filled, and the source files it did not map."""

    supplied: list[str] = field(default_factory=list)
    unmapped_files: list[str] = field(default_factory=list)

    @property
    def not_supplied(self) -> list[str]:
        return [t for t in CANONICAL if t not in self.supplied]


class Adapter(Protocol):
    key: str    # project.key, e.g. REFERENCE or SET_A
    name: str   # project.name
    kind: str   # ingestion_run.adapter, e.g. reference_csv

    def stage(self, session: Session, run_id: int) -> Staged:
        """Create every canonical staging table for this project, inside the caller's
        transaction, and record each file read in source_file."""
        ...


def add_source_file(session: Session, run_id: int, path: Path, row_count: int) -> int:
    """Fingerprint one file read during the run; returns source_file.id."""
    source_file = SourceFile(ingestion_run_id=run_id, path=str(path.relative_to(REPO_ROOT)),
                             sha256=sha256_of(path), row_count=row_count)
    session.add(source_file)
    session.flush()
    return source_file.id


def write_staging(session: Session, table: str, rows: list[dict],
                  columns: list[str] | None = None) -> None:
    """Create staging.<table> and insert rows (each with source_file_id and source_row).

    columns defaults to the canonical ones. Extra columns are allowed: promotion ignores
    them, but they are kept in each core row's source_payload, so nothing read is lost.
    """
    columns = columns or CANONICAL[table]
    missing = [c for c in CANONICAL[table] if c not in columns]
    if missing:
        raise ValueError(f"staging.{table} lacks canonical columns {missing}")
    seen = [r["source_row"] for r in rows]
    if len(seen) != len(set(seen)):
        raise ValueError(f"staging.{table}: source_row must be unique within the table")
    staging = Table(
        table, MetaData(schema="staging"),
        Column("source_file_id", Integer, nullable=False),
        Column("source_row", Integer, nullable=False),  # 1 = first data row
        *[Column(name, Text) for name in columns],
    )
    staging.create(session.connection())
    if rows:
        session.execute(staging.insert(), [
            {"source_file_id": r["source_file_id"], "source_row": r["source_row"],
             **{c: r.get(c, "") for c in columns}} for r in rows])
