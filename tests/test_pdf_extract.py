"""W4-01: PDF extraction against the real corpus (read-only, no network, no LLM)."""

import pytest

from delivery_assurance.pdf_extract import DOCUMENTS, extract, load_registry


@pytest.fixture(scope="module")
def docs():
    return {doc_id: extract(DOCUMENTS / name, doc_id) for name, doc_id in load_registry().items()}


def by_number(doc, number):
    return next(s for s in doc.sections if s.number == number)


def test_every_pdf_yields_numbered_sections(docs):
    assert len(docs) == 8
    for doc in docs.values():
        assert doc.title and doc.sections
        assert doc.sections[0].number == "1"
        assert all(s.paragraphs or s.tables or s.figures for s in doc.sections), doc.document_id


def test_heading_levels_and_parents(docs):
    doc = docs["DOC-05"]
    assert [s.number for s in doc.sections if s.level == 1] == ["1", "2", "3", "4", "5", "6", "7"]
    sub = by_number(doc, "3.3")
    assert (sub.title, sub.level, sub.parent, sub.page_start) == ("Delivery Assurance Workflow", 2, "3", 4)


def test_wrapped_subtitle_is_joined_not_a_section(docs):
    doc = docs["DOC-05"]
    assert doc.subtitle.endswith("execution evidence and release decisioning")
    assert doc.preamble[0].startswith("Document status:")


def test_running_footer_is_dropped(docs):
    for doc in docs.values():
        for s in doc.sections:
            assert not any("Northstar Commerce - AI Delivery Assurance Capstone" in p
                           for p in s.paragraphs), (doc.document_id, s.number)


def test_section_spans_a_page_break(docs):
    sec = by_number(docs["DOC-05"], "1.2")
    assert (sec.page_start, sec.page_end) == (1, 2)
