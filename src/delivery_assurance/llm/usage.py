"""TokenOps log: one row per LLM call in the `llm_call` table (W3-01, ADR 0003).

This module is the project's own: it knows nothing about any provider.

The table has its own MetaData, separate from models.Base, because
`rebuild-db` drops and recreates every table in models.Base. Usage history
must survive a data reload, so it lives outside that set.
"""

import hashlib
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Connection, DateTime, MetaData, Numeric, String, Text, func, insert
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from delivery_assurance.models import NAMING


class UsageBase(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class LlmCall(UsageBase):
    """One completed LLM call: what was asked of which model, and what it cost."""

    __tablename__ = "llm_call"
    id: Mapped[int] = mapped_column(primary_key=True)
    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                server_default=func.now())
    provider: Mapped[str] = mapped_column(Text)          # e.g. "anthropic"
    model: Mapped[str] = mapped_column(Text)             # model that answered
    effort: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)    # caller's name, e.g. ac-classifier@v1
    prompt_hash: Mapped[str] = mapped_column(String(64))  # sha256 of the instructions
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]                           # includes thinking tokens
    cache_read_tokens: Mapped[int]
    cache_write_tokens: Mapped[int]
    latency_ms: Mapped[int]
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))  # NULL: no price known
    stop_reason: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(Text)  # provider's ID, for support tickets


def prompt_hash(instructions: str) -> str:
    """Fingerprint of the instructions (system prompt), not of the input.

    The input changes on every call (a different AC each time), so hashing it
    would tell us nothing. Hashing the instructions catches a prompt that was
    edited without its version being bumped: same version, two hashes.
    """
    return hashlib.sha256(instructions.encode("utf-8")).hexdigest()


def ensure_table(conn: Connection) -> None:
    """Create llm_call if it doesn't exist yet. Never drops anything."""
    UsageBase.metadata.create_all(conn, checkfirst=True)


def record(conn: Connection, **fields) -> int:
    """Insert one llm_call row and return its id."""
    ensure_table(conn)
    return conn.execute(insert(LlmCall).values(**fields).returning(LlmCall.id)).scalar_one()
