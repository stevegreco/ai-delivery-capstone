"""Where every block comes from (W8-28): the three labels on the Guided and Records pages."""

import re

import pytest

from delivery_assurance.review import approve
from delivery_assurance.review_tests import approve_test
from delivery_assurance.web.core import HERE
from test_web_reviews import candidate, client, conn, generated, post  # noqa: F401

AI, RULES, RECORDS = "Written by AI", "Worked out by fixed rules", "From your records"
DOCUMENTS, DANA = "From your documents", "Written by AI, approved by Dana Lee"
P, AT = "/p/REFERENCE", "/guided/p/REFERENCE/R26.10"


def labels(html: str) -> set[str]:
    """The words of every label. Each must have an icon, so color is never the only signal."""
    found = re.findall(r'<span class="who(?: ai| rule)?">(<svg.*?</svg>)?([^<]+)</span>', html)
    return {words for icon, words in found if icon}


@pytest.mark.parametrize("path, expected", [
    (f"{P}/releases", {RULES}),
    (f"{P}/releases/R26.10", {RULES, RECORDS, "Rated by AI"}),
    (f"{P}/releases/R26.10/coverage", {RULES, RECORDS}),
    (f"{P}/items/REQ-059", {RULES, RECORDS}),
    (f"{P}/changes", {RULES, RECORDS, DOCUMENTS}),
    (f"{P}/traceability?release=R26.10", {RECORDS, "Status worked out by fixed rules"}),
    ("/draft/test/AC-0092", {RECORDS, DOCUMENTS}),
    (AT, {RULES}),
    (f"{AT}/plan", {RULES}),
    (f"{AT}/changes", {RECORDS}),
    (f"{AT}/draft/test/AC-0092", {RECORDS, DOCUMENTS}),
    (f"{AT}/ask?q=refund", {DOCUMENTS}),
])
def test_a_page_says_where_its_blocks_come_from(client, path, expected):  # noqa: F811
    assert expected <= labels(client.get(path).text)


def test_approved_ai_text_keeps_its_label_beside_loaded_records(client, conn):  # noqa: F811
    _, ac = approve(conn, candidate(conn), "Dana Lee", None)
    _, tc = approve_test(conn, generated(conn), "Dana Lee")
    for path in (f"{P}/items/{ac}", f"{P}/items/{tc}", f"{P}/items/REQ-030", f"{P}/items/REQ-014",
                 f"{P}/traceability?view=tests", "/review/history", f"{AT}/trail/AC-0044", f"{AT}/trail/{ac}"):
        assert DANA in labels(client.get(path).text), path
    assert not any(words.startswith(AI) for words in labels(client.get(f"{P}/items/AC-0092").text.split(tc)[0]))


def test_a_draft_says_which_part_is_whose(client, conn):  # noqa: F811
    ref = f"T{generated(conn, questions=['Which code?'])}"
    assert {AI, RULES, RECORDS} <= labels(client.get(f"/review/{ref}").text)
    post(client, ref, action="reject", note="dup")
    history = labels(client.get("/review/history").text)
    assert {AI, RECORDS} <= history and not any("approved by Ana" in words for words in history)


def test_pages_with_one_kind_of_content_have_no_labels(client):  # noqa: F811
    for path in ("/projects", "/runs", "/quality"):
        assert not labels(client.get(path).text), path


def test_no_template_words_a_source_its_own_way():
    """One label, one wording: the old phrases and the violet badge don't come back."""
    for file in (HERE / "templates").rglob("*.html"):
        page = file.read_text()
        for old in ("Decided by fixed rules, never AI", "Fixed rules choose the action, not AI",
                    '<ds-badge variant="info"', "AI-extracted"):
            assert old not in page, (file.name, old)
        if file.name != "labels.html":
            assert 'class="who ai"' not in page and 'class="who rule"' not in page, file.name
