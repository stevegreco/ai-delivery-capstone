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


def all_tables(doc):
    return [t for s in doc.sections for t in s.tables]


def test_one_table_per_document_except_the_archive(docs):
    counts = {doc_id: len(all_tables(doc)) for doc_id, doc in docs.items()}
    assert counts == {**{f"DOC-0{n}": 1 for n in range(1, 8)}, "DOC-98": 0}


def test_overflowing_cells_are_repaired(docs):
    table = all_tables(docs["DOC-05"])[0]
    assert table["header"] == ["Risk", "Expected Control", "Release Impact"]
    assert table["rows"][0][:2] == ["P0 requirement has no active test",
                                    "Coverage gap must be reviewed"]
    assert table["rows"][1][:2] == ["Current and archived requirement conflict",
                                    "Current approved version wins"]
    assert [1, 0] in table["repaired_cells"]
    # A word that only crosses a column's text-start x is not split (DOC-07 "field").
    assert all_tables(docs["DOC-07"])[0]["rows"][0][0] == "CR-011 new mandatory checkout field"


def test_table_text_is_not_also_in_the_prose(docs):
    section = by_number(docs["DOC-05"], "4")
    assert not any("Expected Control" in p for p in section.paragraphs)
    assert section.tables[0]["table_id"] == "DOC-05-T1"


def test_workflow_figure_is_located_with_its_caption(docs):
    fig05 = by_number(docs["DOC-05"], "3.3").figures[0]
    fig01 = by_number(docs["DOC-01"], "3.3").figures[0]
    assert fig05["figure_id"] == "DOC-05-F1" and fig05["page"] == 4
    assert fig05["caption"].startswith("Figure: requirement-to-evidence")
    assert fig05["image_sha256"] == fig01["image_sha256"]  # same picture in both documents
    assert not any(p.startswith("Figure:") for p in by_number(docs["DOC-05"], "3.3").paragraphs)


def test_page_break_splits_finished_paragraphs_and_joins_unfinished_ones(docs):
    # DOC-05 page 1 ends a sentence; page 2 starts a new paragraph.
    sec = by_number(docs["DOC-05"], "1.2")
    assert all(len(p) < 1000 for p in sec.paragraphs)
    # DOC-05 page 3 ends mid-sentence ("...ambiguity, the"); page 4 continues it.
    sec = by_number(docs["DOC-05"], "3.2")
    assert any("material ambiguity, the delivery process" in p for p in sec.paragraphs)
