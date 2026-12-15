"""Generated test cases waiting for review (W5-03): table test_candidate.

Same idea as ac_candidate (W5-02): a generated test is a proposal, so it lives
outside core, on UsageBase, where rebuild-db never drops it. The review gate turns
an approved one into a test_case row plus the trace_link that ties it to its AC.

status: DRAFT     in the review queue
        APPROVED  / REJECTED: the reviewer's final decision
        EVAL      made by golden-eval to be scored, never reviewable

test_values says where each value in the test came from (D4, 2026-12-09):
        STATED       written in a cited source
        SAMPLE       taken from a cited sample payload
        DERIVED      one step past a stated limit (500 ms -> 501 ms)
        PLACEHOLDER  not documented anywhere: <max retries>
"""

from datetime import datetime

from sqlalchemy import (ARRAY, CheckConstraint, Connection, DateTime, ForeignKey, Text, func,
                        insert)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.grounded_output import GroundedOutput  # noqa: F401  (FK target)
from delivery_assurance.llm.usage import UsageBase

# The dataset's own test types (D3). "Exception" tests are FAILURE_RECOVERY here.
TEST_TYPES = ("POSITIVE", "NEGATIVE", "BOUNDARY", "SECURITY", "FAILURE_RECOVERY")


class TestCandidate(UsageBase):
    __test__ = False  # not a pytest test class, despite the name
    __tablename__ = "test_candidate"
    __table_args__ = (
        CheckConstraint("status IN ('DRAFT', 'APPROVED', 'REJECTED', 'EVAL')", name="status"),
        CheckConstraint("check_status IN ('OK', 'FLAGGED', 'BLOCKED')", name="check_status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    grounded_output_id: Mapped[int] = mapped_column(ForeignKey("grounded_output.id"))
    project: Mapped[str] = mapped_column(Text)
    requirement: Mapped[str] = mapped_column(Text)        # external ID, e.g. REQ-030
    source_ac: Mapped[str] = mapped_column(Text)          # the approved AC it verifies
    position: Mapped[int]                                 # 1..n within its run
    title: Mapped[str] = mapped_column(Text)
    test_type: Mapped[str] = mapped_column(Text)
    preconditions: Mapped[str] = mapped_column(Text)
    steps: Mapped[list] = mapped_column(JSONB)            # list of strings, in order
    expected_result: Mapped[str] = mapped_column(Text)
    endpoint: Mapped[str | None] = mapped_column(Text)    # e.g. API-003; NULL: not an API test
    expected_status: Mapped[int | None]                   # HTTP code; NULL: none documented
    test_values: Mapped[list] = mapped_column(JSONB)      # [{name, value, source, cite, limit}]
    cited_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))  # chunks, ACs, endpoints, samples
    check_status: Mapped[str] = mapped_column(Text)       # OK, FLAGGED or BLOCKED
    problems: Mapped[list] = mapped_column(JSONB)         # what the deterministic checks found
    verdict: Mapped[dict | None] = mapped_column(JSONB)   # the judge's; NULL if not judged
    status: Mapped[str] = mapped_column(Text, server_default="DRAFT")


def record_test(conn: Connection, **fields) -> int:
    """Insert one test_candidate row and return its id."""
    UsageBase.metadata.create_all(conn, checkfirst=True)
    return conn.execute(insert(TestCandidate).values(**fields)
                        .returning(TestCandidate.id)).scalar_one()
