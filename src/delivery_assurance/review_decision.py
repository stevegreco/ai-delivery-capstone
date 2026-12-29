"""The human review gate's audit trail (W5-04): table review_decision.

One row per reviewer action on a generated item. Append-only: a decision is
never updated or deleted, so the table is the full history of who did what to
which candidate, when, and with what text.

    APPROVE  the candidate's current text becomes an acceptance_criterion row,
             or a test_case and its trace_link (origin AI_APPROVED);
             external_id is the new AC's or test's ID
    EDIT     the reviewer's new text; candidate stays DRAFT, re-checked (D5)
    REJECT   the candidate is closed; note says why

Decisions D1-D8 (2026-12-08):
  D1 its own table on UsageBase, so rebuild-db never drops it;
  D7 item_type names what was reviewed: 'ac_candidate' (candidate_id) or, since
     W5-03, 'test_candidate' (test_candidate_id). Two columns, so each keeps a
     real foreign key; a CHECK makes sure exactly the right one is set;
  D8 requirement_version is the version the reviewer saw, so a later change
     to the requirement shows up as a stale approval.
"""

from datetime import datetime

from sqlalchemy import (CheckConstraint, Connection, DateTime, ForeignKey, Index, Text, func,
                        inspect, text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.ac_candidate import AcCandidate  # noqa: F401  (FK target)
from delivery_assurance.llm.usage import UsageBase
from delivery_assurance.test_candidate import TestCandidate  # noqa: F401  (FK target)
from delivery_assurance.defect_log import DefectLog  # noqa: F401  (so that create_all makes its table)
from delivery_assurance.test_log import TestLog  # noqa: F401  (so that create_all makes its table)

ITEM_TYPE = "item_type IN ('ac_candidate', 'test_candidate')"
ONE_ITEM = ("(item_type = 'ac_candidate' AND candidate_id IS NOT NULL "
            "AND test_candidate_id IS NULL) OR (item_type = 'test_candidate' "
            "AND test_candidate_id IS NOT NULL AND candidate_id IS NULL)")
ACTIONS = ("APPROVE", "EDIT", "REJECT")


class ReviewDecision(UsageBase):
    __tablename__ = "review_decision"
    __table_args__ = (
        CheckConstraint("action IN ('APPROVE', 'EDIT', 'REJECT')", name="action"),
        CheckConstraint(ITEM_TYPE, name="item_type"),
        CheckConstraint(ONE_ITEM, name="one_item"),
        # A rejection always says why; an edit always has new text.
        CheckConstraint("action <> 'REJECT' OR coalesce(note, '') <> ''", name="reject_has_note"),
        CheckConstraint("action <> 'EDIT' OR after IS NOT NULL", name="edit_has_text"),
        CheckConstraint("action <> 'APPROVE' OR (after IS NOT NULL AND external_id IS NOT NULL)",
                        name="approve_has_text_and_id"),
        # One final decision per candidate: approve or reject, never both, never twice.
        Index("uq_review_decision_final", "item_type", "candidate_id", unique=True,
              postgresql_where=text("action IN ('APPROVE', 'REJECT')")),
        Index("uq_review_decision_final_test", "test_candidate_id", unique=True,
              postgresql_where=text("action IN ('APPROVE', 'REJECT')")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    item_type: Mapped[str] = mapped_column(Text, server_default="ac_candidate")
    candidate_id: Mapped[int | None] = mapped_column(ForeignKey("ac_candidate.id"))
    test_candidate_id: Mapped[int | None] = mapped_column(ForeignKey("test_candidate.id"))
    action: Mapped[str] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(Text)
    before: Mapped[dict] = mapped_column(JSONB)          # the text the reviewer saw, by field
    after: Mapped[dict | None] = mapped_column(JSONB)    # text approved or edited to; NULL on REJECT
    diff: Mapped[str | None] = mapped_column(Text)       # unified diff before -> after; NULL if same
    note: Mapped[str | None] = mapped_column(Text)
    check_status: Mapped[str] = mapped_column(Text)      # status of the text acted on: OK/FLAGGED/BLOCKED/EDITED
    problems: Mapped[list] = mapped_column(JSONB, server_default="[]")  # deterministic re-check (EDIT)
    requirement: Mapped[str] = mapped_column(Text)       # external ID
    requirement_version: Mapped[str | None] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text)  # the new AC's or test's ID, on APPROVE


def ensure_review_tables(conn: Connection) -> None:
    """Create the review tables, or bring a W5-04 review_decision up to W5-03's shape.

    create_all only creates missing tables; it never alters one. review_decision is
    the one table that can't be dropped and rebuilt, because it is the only record of
    what people decided. So the change is made in place and only adds: existing rows
    keep their values, and W5-04 code can still read and write the table.
    """
    UsageBase.metadata.create_all(conn, checkfirst=True)
    if "test_candidate_id" in {c["name"] for c in inspect(conn).get_columns("review_decision")}:
        return
    for statement in (
        "ALTER TABLE review_decision ALTER COLUMN candidate_id DROP NOT NULL",
        "ALTER TABLE review_decision ADD COLUMN test_candidate_id integer "
        "CONSTRAINT fk_review_decision_test_candidate_id "
        "REFERENCES test_candidate (id)",
        "ALTER TABLE review_decision DROP CONSTRAINT ck_review_decision_item_type",
        f"ALTER TABLE review_decision ADD CONSTRAINT ck_review_decision_item_type CHECK ({ITEM_TYPE})",
        f"ALTER TABLE review_decision ADD CONSTRAINT ck_review_decision_one_item CHECK ({ONE_ITEM})",
        "CREATE UNIQUE INDEX uq_review_decision_final_test ON review_decision "
        "(test_candidate_id) WHERE action IN ('APPROVE', 'REJECT')",
    ):
        conn.execute(text(statement))
