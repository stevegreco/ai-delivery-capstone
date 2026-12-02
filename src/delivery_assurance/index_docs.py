"""Build the retrieval index: `uv run index-docs` (W4-02/W4-03, ADR 0004).

Chunks the extracted PDFs, embeds every chunk, and stores both in doc_chunk.
The table is derived data, so each run drops and rebuilds it in one
transaction. It is separate from rebuild-db: reloading the CSVs doesn't
re-embed, and re-chunking doesn't reload the CSVs.

doc_chunk has its own MetaData (like llm_call) and joins to source_document
on the registry ID, with no foreign key: rebuild-db drops and recreates
source_document, and a foreign key from here would block that drop. Instead,
this command refuses to index a chunk whose document isn't in the registry.
"""

from pgvector.sqlalchemy import Vector
from sqlalchemy import Computed, Connection, Index, MetaData, Text, insert, text
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from delivery_assurance.chunking import chunk_docs, load_docs, load_figures
from delivery_assurance.db import get_engine
from delivery_assurance.embed import DIMENSIONS, MODEL, embed_passages
from delivery_assurance.models import NAMING


class ChunkBase(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class DocChunk(ChunkBase):
    __tablename__ = "doc_chunk"
    __table_args__ = (Index("ix_doc_chunk_tsv", "tsv", postgresql_using="gin"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    chunk_id: Mapped[str] = mapped_column(Text, unique=True)
    document_id: Mapped[str] = mapped_column(Text)  # source_document.external_id
    section: Mapped[str] = mapped_column(Text)
    section_title: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)         # prose | table | figure
    page_start: Mapped[int]
    page_end: Mapped[int]
    heading: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    search_text: Mapped[str] = mapped_column(Text)
    # Keyword index: Postgres keeps this in step with search_text by itself.
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', search_text)", persisted=True))
    embedding = mapped_column(Vector(DIMENSIONS))
    embedding_model: Mapped[str] = mapped_column(Text)


def check_registry(conn: Connection, doc_ids: set[str]) -> None:
    known = set(conn.execute(text("SELECT external_id FROM source_document")).scalars())
    missing = doc_ids - known
    if missing:
        raise RuntimeError(f"Not in source_document (run rebuild-db?): {sorted(missing)}")


def build_index(conn: Connection) -> dict:
    chunk_set = chunk_docs(load_docs(), load_figures())
    chunks = chunk_set.chunks
    check_registry(conn, {c.document_id for c in chunks})

    conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    ChunkBase.metadata.drop_all(conn)
    ChunkBase.metadata.create_all(conn)
    vectors = embed_passages([c.search_text for c in chunks])
    conn.execute(insert(DocChunk), [
        dict(chunk_id=c.chunk_id, document_id=c.document_id, section=c.section,
             section_title=c.section_title, kind=c.kind, page_start=c.page_start,
             page_end=c.page_end, heading=c.heading, body=c.body, search_text=c.search_text,
             embedding=v, embedding_model=MODEL)
        for c, v in zip(chunks, vectors)])
    return {"chunks": len(chunks),
            "boilerplate_paragraphs": len(chunk_set.boilerplate),
            "boilerplate_copies_cut": sum(chunk_set.boilerplate.values())}


def main() -> None:
    with get_engine().begin() as conn:
        stats = build_index(conn)
        rows = conn.execute(text("""
            SELECT c.document_id, d.status, d.version, count(*) FROM doc_chunk c
            JOIN source_document d ON d.external_id = c.document_id
            GROUP BY 1, 2, 3 ORDER BY 1""")).all()
    print(f"Indexed {stats['chunks']} chunks with {MODEL}. "
          f"Boilerplate: {stats['boilerplate_paragraphs']} paragraph(s), "
          f"{stats['boilerplate_copies_cut']} copies not indexed.")
    for doc, status, version, n in rows:
        print(f"  {doc}  v{version:<4} {status:<8} {n} chunks")
