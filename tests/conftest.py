"""Shared by the tests that check the reference data's known answers."""

from contextlib import contextmanager

from sqlalchemy import text

from delivery_assurance.db import get_engine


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
