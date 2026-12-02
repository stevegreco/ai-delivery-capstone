"""Turn the extracted PDFs (W4-01) into retrieval chunks (W4-02, ADR 0004).

Pure functions over data/extracted/*.json: no database, no model. That keeps
the chunking rules testable on their own; index_docs.py stores the result.

Rules (ADR 0004):
- One prose chunk per numbered section: its paragraphs, minus boilerplate.
- One chunk per table, rendered with the header on every row so each row
  still reads correctly once it is cut away from the page.
- One chunk per figure that has been read into steps (W4-01 diagram JSON).
- A paragraph that appears word for word in BOILERPLATE_MIN or more sections
  across the corpus is boilerplate: counted, not indexed. A section left with
  no text after that produces no prose chunk.

Version, status and effective date are NOT copied onto chunks. They live in
source_document (from document_registry.csv) and are joined at query time.
"""

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

EXTRACTED = Path(__file__).parents[2] / "data" / "extracted"
BOILERPLATE_MIN = 3  # sections a paragraph must repeat in to count as boilerplate


@dataclass(frozen=True)
class Chunk:
    chunk_id: str          # e.g. DOC-02§4.1, DOC-02-T1, DOC-05-F1
    document_id: str       # registry ID, e.g. DOC-02
    section: str           # section number, e.g. "4.1"
    section_title: str
    kind: str              # prose | table | figure
    page_start: int
    page_end: int
    heading: str           # document title + section, prepended when embedding
    body: str

    @property
    def search_text(self) -> str:
        """What keyword and vector search actually see."""
        return f"{self.heading}\n{self.body}"


@dataclass(frozen=True)
class ChunkSet:
    chunks: list[Chunk]
    boilerplate: dict[str, int]  # boilerplate paragraph -> number of sections it was cut from


def load_docs(folder: Path = EXTRACTED) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(folder.glob("DOC-*.json"))]


def load_figures(folder: Path = EXTRACTED) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted((folder / "figures").glob("*.json"))]


def find_boilerplate(docs: list[dict]) -> Counter:
    """Count, per paragraph, how many sections (and preambles) it appears in."""
    seen: Counter = Counter()
    for doc in docs:
        seen.update(set(doc["preamble"]))
        for s in doc["sections"]:
            seen.update(set(s["paragraphs"]))
    return Counter({p: n for p, n in seen.items() if n >= BOILERPLATE_MIN})


def render_table(table: dict) -> str:
    """Each row as `Header: value; Header: value` so a row stands on its own."""
    header = table["header"]
    return "\n".join("; ".join(f"{h}: {v}" for h, v in zip(header, row)) for row in table["rows"])


def render_figure(fig: dict) -> str:
    steps = " -> ".join(s["label"] for s in sorted(fig["steps"], key=lambda s: s["order"]))
    return f"{fig['caption']}\nSteps: {steps}"


def chunk_docs(docs: list[dict], figures: list[dict]) -> ChunkSet:
    boiler = find_boilerplate(docs)
    by_appearance = {}  # (document_id, section) -> figure JSON, incl. also_appears_in copies
    for fig in figures:
        by_appearance[(fig["citation"]["document_id"], fig["citation"]["section"])] = fig
        for copy in fig.get("also_appears_in", []):
            by_appearance[(copy["document_id"], copy["section"])] = fig

    chunks: list[Chunk] = []
    for doc in docs:
        doc_id = doc["document_id"]
        for s in doc["sections"]:
            heading = f"{doc['title']} | {doc_id} §{s['number']} {s['title']}"
            common = dict(document_id=doc_id, section=s["number"], section_title=s["title"])
            body = "\n\n".join(p for p in s["paragraphs"] if p not in boiler)
            if body:
                chunks.append(Chunk(f"{doc_id}§{s['number']}", kind="prose", heading=heading,
                                    body=body, page_start=s["page_start"],
                                    page_end=s["page_end"], **common))
            for t in s["tables"]:
                chunks.append(Chunk(t["table_id"], kind="table", heading=heading,
                                    body=render_table(t), page_start=t["page"],
                                    page_end=t["page"], **common))
            fig = by_appearance.get((doc_id, s["number"]))
            for f in s["figures"]:
                if fig:  # a figure nobody has read yet has no text to index
                    chunks.append(Chunk(f["figure_id"], kind="figure", heading=heading,
                                        body=render_figure(fig), page_start=f["page"],
                                        page_end=f["page"], **common))
    return ChunkSet(chunks, dict(boiler))
