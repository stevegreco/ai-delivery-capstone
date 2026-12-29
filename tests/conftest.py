"""Shared by the tests that check the reference data's known answers."""

import os
from contextlib import contextmanager

from sqlalchemy import text

from delivery_assurance.db import get_engine
from parallel_db import pytest_configure, pytest_unconfigure  # noqa: F401  (pytest finds hooks here)

# No test may pay by accident. load_dotenv() finds the real keys in a parent folder's .env, but it
# never replaces a variable that is already set. So a call that slips past a fake is refused.
if not os.environ.get("RUN_LIVE_LLM"):
    os.environ["ANTHROPIC_API_KEY"] = os.environ["OPENAI_API_KEY"] = "no-paid-calls-in-tests"


@contextmanager
def loaded_only():
    """A connection that sees only rows loaded from the CSVs. Approved AI rows are part of
    the real graph and change coverage (that is their job), so expected numbers taken from
    the CSVs hold only without them. They are deleted in a transaction that is rolled back."""
    with get_engine().connect() as conn:
        tx = conn.begin()
        for table in ("trace_link", "test_case", "acceptance_criterion"):
            conn.execute(text(f"DELETE FROM {table} WHERE origin <> 'HUMAN'"))
        yield conn
        tx.rollback()
