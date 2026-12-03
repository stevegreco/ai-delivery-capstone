"""The cited-section finding behind ADR 0005, kept true by a test. No database."""

from collections import Counter

from delivery_assurance.cited_sections import classify


def test_most_requirement_citations_point_at_missing_or_boilerplate_sections():
    rows = classify()
    assert len(rows) == 135
    assert Counter(v for *_, v in rows) == {"MISSING": 77, "BOILERPLATE": 54, "CONTENT": 4}


def test_the_only_sections_with_content_are_the_workflow_diagram_sections():
    content = {(d, s) for _, d, s, v in classify() if v == "CONTENT"}
    assert content == {("DOC-01", "3.3"), ("DOC-05", "3.3")}
