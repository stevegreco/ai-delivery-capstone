"""The provenance record for one grounded answer (W5-01): table grounded_output.

One row says how an output was produced: which question, which retrieval
settings, which chunks were in the pack (in pack order, so [n] can be resolved
later), which llm_call rows did the answering and the judging (and through them
the model, prompt version, prompt hash and cost), and what the checks found. A run whose reply failed validation or was refused is
recorded too, as ERROR, with the paid call it made.

Like llm_call, this is a log: it lives on UsageBase, so rebuild-db never drops it.
"""

from datetime import datetime

from sqlalchemy import ARRAY, Connection, DateTime, ForeignKey, Text, func, insert
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.llm.usage import UsageBase


class GroundedOutput(UsageBase):
    __tablename__ = "grounded_output"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    question: Mapped[str] = mapped_column(Text)
    retrieval_method: Mapped[str] = mapped_column(Text)
    k: Mapped[int]
    include_archived: Mapped[bool]
    chunk_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))   # chunk_ids[n-1] = citation [n]
    prompt_version: Mapped[str] = mapped_column(Text)            # the answer prompt
    answer_call_id: Mapped[int] = mapped_column(ForeignKey("llm_call.id"))
    judge_call_id: Mapped[int | None] = mapped_column(ForeignKey("llm_call.id"))  # NULL: not judged
    answer: Mapped[dict | None] = mapped_column(JSONB)           # {claims, not_covered}; NULL on ERROR
    citation_problems: Mapped[list] = mapped_column(JSONB)
    verdicts: Mapped[list] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text)                    # OK, FLAGGED, BLOCKED or ERROR
    error: Mapped[str | None] = mapped_column(Text)              # why, when status is ERROR


def record_output(conn: Connection, **fields) -> int:
    """Insert one grounded_output row and return its id."""
    UsageBase.metadata.create_all(conn, checkfirst=True)
    return conn.execute(insert(GroundedOutput).values(**fields)
                        .returning(GroundedOutput.id)).scalar_one()
