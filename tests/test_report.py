"""W2-03: the coverage report renders the query results as Markdown."""

from delivery_assurance.report import render


def test_report_for_one_release_has_its_gaps_and_no_others():
    md = render("R26.10")
    assert md.startswith("# Coverage report: R26.10")
    assert "(5 release-blocking)" in md
    assert "| REQ-065 | P1 | True | 0 | 0 |" in md
    assert "## R26.11" not in md
