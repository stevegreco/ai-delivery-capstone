"""W2-03: the coverage report renders the query results as Markdown."""

from delivery_assurance.db import get_engine
from delivery_assurance.report import render
from delivery_assurance.traceability import requirement_gaps


def test_report_for_one_release_has_its_gaps_and_no_others():
    md = render("R26.10")
    assert md.startswith("# Coverage report: R26.10")
    with get_engine().connect() as conn:       # approving an AI test closes a gap, so don't fix the number
        blocking = sum(g["release_blocking"] for g in requirement_gaps(conn, "R26.10"))
    assert blocking and f"({blocking} release-blocking)" in md
    assert "| REQ-065 | P1 | True | 0 | 0 |" in md
    assert "## R26.11" not in md
