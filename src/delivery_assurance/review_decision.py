"""The human review gate's audit trail (W5-04): table review_decision.

One row per reviewer action on a generated item. Append-only: a decision is
never updated or deleted, so the table is the full history of who did what to
which candidate, when, and with what text.

    APPROVE  the candidate's current text becomes an acceptance_criterion row
             (origin AI_APPROVED); external_id is the new AC's ID
    EDIT     the reviewer's new text; candidate stays DRAFT, re-checked (D5)
    REJECT   the candidate is closed; note says why

Decisions D1-D8 (2026-12-08):
  D1 its own table on UsageBase, so rebuild-db never drops it;
  D7 item_type names what was reviewed, so W5-03's generated tests can use the
     same gate; today only 'ac_candidate' exists;
  D8 requirement_version is the version the reviewer saw, so a later change
     to the requirement shows up as a stale approval.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.ac_candidate import AcCandidate  # noqa: F401  (FK target)
from delivery_assurance.llm.usage import UsageBase

ACTIONS = ("APPROVE", "EDIT", "REJECT")


class ReviewDecision(UsageBase):
    __tablename__ = "review_decision"
    __table_args__ = (
        CheckConstraint("action IN ('APPROVE', 'EDIT', 'REJECT')", name="action"),
        CheckConstraint("item_type IN ('ac_candidate')", name="item_type"),
        # A rejection always says why; an edit always has new text.
        CheckConstraint("action <> 'REJECT' OR coalesce(note, '') <> ''", name="reject_has_note"),
        CheckConstraint("action <> 'EDIT' OR after IS NOT NULL", name="edit_has_text"),
        CheckConstraint("action <> 'APPROVE' OR (after IS NOT NULL AND external_id IS NOT NULL)",
                        name="approve_has_text_and_id"),
        # One final decision per candidate: approve or reject, never both, never twice.
        Index("uq_review_decision_final", "item_type", "candidate_id", unique=True,
              postgresql_where=text("action IN ('APPROVE', 'REJECT')")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    item_type: Mapped[str] = mapped_column(Text, server_default="ac_candidate")
    candidate_id: Mapped[int] = mapped_column(ForeignKey("ac_candidate.id"))
    action: Mapped[str] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(Text)
    before: Mapped[dict] = mapped_column(JSONB)          # {given, when, then} the reviewer saw
    after: Mapped[dict | None] = mapped_column(JSONB)    # text approved or edited to; NULL on REJECT
    diff: Mapped[str | None] = mapped_column(Text)       # unified diff before -> after; NULL if same
    note: Mapped[str | None] = mapped_column(Text)
    check_status: Mapped[str] = mapped_column(Text)      # status of the text acted on: OK/FLAGGED/BLOCKED/EDITED
    problems: Mapped[list] = mapped_column(JSONB, server_default="[]")  # deterministic re-check (EDIT)
    requirement: Mapped[str] = mapped_column(Text)       # external ID
    requirement_version: Mapped[str | None] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text)  # the new AC's ID, on APPROVE
