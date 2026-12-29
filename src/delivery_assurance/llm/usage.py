"""TokenOps log: one row per LLM call in the `llm_call` table (W3-01, ADR 0003).

This module is the project's own: it knows nothing about any provider.

Nothing here ever drops the table: the history of what was spent has to last.
"""

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Connection, DateTime, MetaData, Numeric, String, Text, func, insert, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {"ck": "ck_%(table_name)s_%(constraint_name)s",
          "uq": "uq_%(table_name)s_%(column_0_N_name)s",
          "fk": "fk_%(table_name)s_%(column_0_name)s"}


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
    # W6-03. NULL on rows logged before then.
    trace_id: Mapped[str | None] = mapped_column(Text)    # shared by the calls of one workflow
    workflow: Mapped[str | None] = mapped_column(Text)    # that workflow, e.g. "test-generation"
    eval_run: Mapped[str | None] = mapped_column(Text)    # the model-eval run it belongs to


ADDED_COLUMNS = ("trace_id", "workflow", "eval_run")

_trace: ContextVar[tuple[str, str] | None] = ContextVar("trace", default=None)
_eval_run: ContextVar[str | None] = ContextVar("eval_run", default=None)


@contextmanager
def trace(workflow: str, trace_id: str | None = None) -> Iterator[str]:
    """Every call made inside shares one trace_id, so a workflow's cost can be added up.

    A trace inside a trace joins the outer one: drafting an AC also classifies it, and
    both belong to the draft. Also works as a decorator: @trace("test-generation").
    trace_id continues an earlier trace: a run that waited for a person (W8-15).
    """
    current = _trace.get()
    if current:
        yield current[0]
        return
    token = _trace.set((trace_id or uuid.uuid4().hex, workflow))
    try:
        yield _trace.get()[0]
    finally:
        _trace.reset(token)


@contextmanager
def eval_run(label: str) -> Iterator[None]:
    """Mark every call made inside as part of one evaluation run. New threads don't inherit
    it: run their work in contextvars.copy_context()."""
    token = _eval_run.set(label)
    try:
        yield
    finally:
        _eval_run.reset(token)


def prompt_hash(instructions: str) -> str:
    """Fingerprint of the instructions (system prompt), not of the input.

    The input changes on every call (a different AC each time), so hashing it
    would tell us nothing. Hashing the instructions catches a prompt that was
    edited without its version being bumped: same version, two hashes.
    """
    return hashlib.sha256(instructions.encode("utf-8")).hexdigest()


def ensure_table(conn: Connection) -> None:
    """Create llm_call if it doesn't exist yet, and add the W6-03 columns to an older one.
    Never drops anything."""
    UsageBase.metadata.create_all(conn, checkfirst=True)
    have = {c["name"] for c in inspect(conn).get_columns("llm_call")}
    for name in ADDED_COLUMNS:
        if name not in have:
            conn.execute(text(f"ALTER TABLE llm_call ADD COLUMN IF NOT EXISTS {name} text"))


def record(conn: Connection, **fields) -> int:
    """Insert one llm_call row and return its id. A call outside any trace gets its own."""
    ensure_table(conn)
    trace_id, workflow = _trace.get() or (uuid.uuid4().hex, None)
    fields = {"trace_id": trace_id, "workflow": workflow, "eval_run": _eval_run.get(), **fields}
    return conn.execute(insert(LlmCall).values(**fields).returning(LlmCall.id)).scalar_one()
