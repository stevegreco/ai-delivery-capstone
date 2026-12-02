"""W4-02: chunking rules over the committed extraction output. No database."""

from collections import Counter

from delivery_assurance.chunking import chunk_docs, load_docs, load_figures

CHUNKS = chunk_docs(load_docs(), load_figures())


def test_every_document_has_chunks_and_ids_are_unique():
    docs = Counter(c.document_id for c in CHUNKS.chunks)
    assert set(docs) == {f"DOC-0{i}" for i in range(1, 8)} | {"DOC-98"}
    ids = [c.chunk_id for c in CHUNKS.chunks]
    assert len(ids) == len(set(ids))


def test_repeated_operational_guidance_is_boilerplate_not_indexed():
    repeated = [p for p in CHUNKS.boilerplate if p.startswith("Delivery assurance requires")]
    assert repeated and all(CHUNKS.boilerplate[p] == 82 for p in repeated)
    assert not any(p in c.body for p in repeated for c in CHUNKS.chunks)
    # Sections that held only boilerplate (the x.1 / x.2 "Operational Guidance") vanish.
    assert not any(c.section_title == "Operational Guidance" for c in CHUNKS.chunks)


def test_table_rows_carry_their_header():
    t = next(c for c in CHUNKS.chunks if c.chunk_id == "DOC-02-T1")
    assert t.kind == "table" and t.section == "4"
    first_row = t.body.splitlines()[0]
    assert first_row.startswith("Risk: P0 requirement has no active test; Expected Control:")


def test_diagram_steps_are_indexed_in_both_documents_that_show_it():
    figs = {c.chunk_id: c for c in CHUNKS.chunks if c.kind == "figure"}
    assert set(figs) == {"DOC-05-F1", "DOC-01-F1"}
    assert "Requirement -> Acceptance Criteria -> Traceability" in figs["DOC-05-F1"].body


def test_every_chunk_has_complete_location_metadata():
    for c in CHUNKS.chunks:
        assert c.document_id and c.section and c.section_title and c.kind
        assert 1 <= c.page_start <= c.page_end
        assert c.body.strip()
