"""W8-29: only text that an AI wrote has a label. Where fixed rules decided, the page says so once."""

import re

import pytest

from delivery_assurance.review import approve
from delivery_assurance.review_tests import approve_test
from delivery_assurance.web.core import HERE
from test_web_reviews import candidate, client, conn, generated, post  # noqa: F401

RULES = "Decided by fixed rules, not AI"
P = "/p/REFERENCE"


def labels(html: str) -> list[str]:
    """The words of every label. Each must have an icon, so color is never the only signal."""
    found = re.findall(r'<span class="who([^"]*)">(<svg.*?</svg>)?([^<]+)</span>', html)
    assert all(kind == " ai" and icon for kind, icon, _ in found), found
    return [words for _, _, words in found]


@pytest.mark.parametrize("path", [f"{P}/releases", f"{P}/releases/R26.10", f"{P}/releases/R26.10/coverage",
                                  f"{P}/items/REQ-059", f"{P}/changes", f"{P}/traceability?release=R26.10"])
def test_a_page_with_a_decision_says_once_that_rules_made_it(client, path):  # noqa: F811
    assert client.get(path).text.count(RULES) == 1


def test_records_have_no_label(client):  # noqa: F811
    for path in (f"{P}/releases", f"{P}/items/AC-0092", f"{P}/items/DEF-0010", f"{P}/changes", "/draft/test/AC-0092",
                 "/ask?q=refund", "/projects", "/runs", "/quality"):
        assert not labels(client.get(path).text), path


def test_approved_ai_text_keeps_its_label_beside_loaded_records(client, conn):  # noqa: F811
    _, ac = approve(conn, candidate(conn), "Dana Lee", None)
    _, tc = approve_test(conn, generated(conn), "Dana Lee")
    for path in (f"{P}/items/{ac}", f"{P}/items/{tc}", f"{P}/items/REQ-030", f"{P}/items/REQ-014",
                 f"{P}/traceability?view=tests", "/review/history"):
        assert "Written by AI, approved by Dana Lee" in labels(client.get(path).text), path


def test_a_draft_is_labeled_and_the_criterion_beside_it_is_not(client, conn):  # noqa: F811
    ref = f"T{generated(conn)}"
    assert set(labels(client.get(f"/review/{ref}").text)) == {"Written by AI"}
    post(client, ref, action="reject", note="dup")
    assert not any("approved by Ana" in words for words in labels(client.get("/review/history").text))


def test_no_template_words_a_source_its_own_way():
    """One label, one wording: the old phrases and the violet badge don't come back."""
    for file in (HERE / "templates").glob("*.html"):
        page = file.read_text()
        for old in ("Decided by fixed rules, never AI", "Fixed rules choose the action, not AI",
                    '<ds-badge variant="info"', "AI-extracted", "From the records", "From your documents"):
            assert old not in page, (file.name, old)
        if file.name != "labels.html":
            assert 'class="who' not in page and RULES not in page, file.name
