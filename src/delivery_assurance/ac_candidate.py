"""Generated acceptance-criterion candidates (W5-02): table ac_candidate.

One row per candidate Given/When/Then. Every candidate is born DRAFT: nothing
here is an acceptance criterion yet. W5-04's review gate is what turns an
approved candidate into an acceptance_criterion row (origin AI_APPROVED).

Why a table of its own instead of AI_SUGGESTED rows in acceptance_criterion
(decision D5, 2026-12-08):
  - acceptance_criterion rows are loaded data: they need a source file and row,
    which a generated candidate doesn't have;
  - rebuild-db drops and reloads the core tables, which would wipe every draft.
Like grounded_output and llm_call, this table lives on UsageBase, so rebuild-db
never drops it.

How a row traces back to how it was made:
  grounded_output_id -> the generation run: question, pack chunk IDs in order,
                        the generate and judge llm_call rows (model, prompt, cost)
  cited_chunk_ids    -> what this candidate rests on, already resolved from pack
                        numbers by code
  classifier_call_id -> the W3 classifier call that rated it
"""

from datetime import datetime

from sqlalchemy import ARRAY, Connection, DateTime, ForeignKey, Text, func, insert
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.grounded_output import GroundedOutput  # noqa: F401  (FK target)
from delivery_assurance.llm.usage import UsageBase


class AcCandidate(UsageBase):
    __tablename__ = "ac_candidate"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    grounded_output_id: Mapped[int] = mapped_column(ForeignKey("grounded_output.id"))
    project: Mapped[str] = mapped_column(Text)
    requirement: Mapped[str] = mapped_column(Text)        # external ID, e.g. REQ-014
    source_ac: Mapped[str] = mapped_column(Text)          # the AC it rewrites, e.g. AC-0044
    position: Mapped[int]                                 # 1..n within its run
    given: Mapped[str] = mapped_column(Text)
    when: Mapped[str] = mapped_column(Text)
    then: Mapped[str] = mapped_column(Text)
    cited_chunk_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))
    check_status: Mapped[str] = mapped_column(Text)       # OK, FLAGGED or BLOCKED
    problems: Mapped[list] = mapped_column(JSONB)         # citation and number problems
    verdict: Mapped[dict | None] = mapped_column(JSONB)   # the judge's; NULL if not judged
    classifier_label: Mapped[str | None] = mapped_column(Text)  # NULL if BLOCKED (not rated)
    classifier_reasons: Mapped[list | None] = mapped_column(JSONB)
    classifier_call_id: Mapped[int | None] = mapped_column(ForeignKey("llm_call.id"))
    status: Mapped[str] = mapped_column(Text, server_default="DRAFT")  # W5-04 changes it


def record_candidate(conn: Connection, **fields) -> int:
    """Insert one ac_candidate row (status DRAFT) and return its id."""
    UsageBase.metadata.create_all(conn, checkfirst=True)
    return conn.execute(insert(AcCandidate).values(**fields)
                        .returning(AcCandidate.id)).scalar_one()
