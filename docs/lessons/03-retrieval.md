# Lesson 03: Retrieval

**Covers:** W4-01 PDF extraction (W4-02 to W4-04 are added here as they land)
**Code:** `src/delivery_assurance/pdf_extract.py`, `pdf_tables.py`, `diagram.py`, `llm/` · **Decisions:** [ADR 0003](../adr/0003-llm-provider.md) · **Notes:** [pdf-extraction.md](../notes/pdf-extraction.md)

Retrieval can only find what ingestion kept. Before chunking or embeddings, each PDF has to become text that still knows where it came from: which document, which section, which page, and whether it was prose, a table row or a figure.

## Part 1: PDF extraction (W4-01)

### What was built

| Command | Output | LLM? |
|---|---|---|
| `uv run extract-pdfs` | `data/extracted/DOC-NN.json`: title, subtitle, preamble, numbered sections with page span, paragraphs, tables and figure locations | No. Deterministic, free, re-runnable |
| `uv run read-diagram --yes` | `data/extracted/figures/DOC-05-F1.json`: 7 ordered steps, 6 edges, citation | One call, $0.0071, logged as an `llm_call` row |

A PDF has no paragraphs, headings or tables. It has characters placed at coordinates in a font. Every structure in the output is inferred:

- **Headings** = bold, ≥ 11pt, and starting with a section number. Font size alone fails because the subtitle is the same size as a section heading.
- **Paragraphs** = a vertical gap of more than 5pt between lines. At a page break the gap means nothing, so a sentence-ending rule decides.
- **Tables** = ruled grids found by `pdfplumber`. Each cell's text is assigned by **drawing order**, not by geometry. The generator draws one cell's text at a time, so a run of characters belongs to the column where it starts, even when it spills over the border. Cropping by borders cut `test` into `tes` + `t` and mixed two overlapping strings into `Ccounrrfelicntt`.
- **Figures** = embedded images, with the italic caption lines below them. The image's sha256 showed that DOC-01 and DOC-05 contain the same diagram.

The diagram is the one thing code can't read. Its seven step names exist only as pixels. `read-diagram` crops the figure and sends it with its caption, and nothing else, through `complete(..., attachments=[Attachment("image/png", ...)])`. The adapter turns the project's `Attachment` into a Claude image block, so no other module knows the provider's format (ADR 0003). The reply is checked (steps numbered 1..n, no empty labels, edges between real steps) before it is saved with:

- **citation:** DOC-05, §3.3, page 4, the figure's box on the page, the image sha256 and the PDF's sha256
- **also_appears_in:** DOC-01 §3.3 page 4
- **read_by:** model, prompt version and hash, `llm_call` id, cost

### Decisions and the options considered

| Decision | Chosen | Alternative not taken | Why |
|---|---|---|---|
| PDF library | `pdfplumber` (MIT) | PyMuPDF; `pypdf`; sending every PDF to Claude | Character positions, fonts and table finding in one library. PyMuPDF is AGPL. `pypdf` has no positions or tables. An LLM for what code can do reliably costs money and isn't repeatable |
| Output | JSON per document, committed | Postgres tables now | Reviewable diffs; chunks and embeddings (W4-02/03) decide what goes in the database |
| Headings | Bold + size + section number | Font size only; numbering only | Size alone catches the subtitle; numbering alone could catch body text starting with a number |
| Tables | Rows stored apart from prose, overflow repaired, repairs listed | Leave tables in the text | Text extraction runs table cells together into nonsense sentences |
| Diagram | Cropped image + caption to Claude, one call, result committed | Whole PDF page; manual transcription | Fewest tokens and no nearby paragraph to copy from, so the steps provably came from the image |
| Reply format | JSON asked for in the prompt, checked in code | Structured outputs | Structured outputs arrive in the adapter with W3-03; one call didn't justify changing the adapter twice |

### Where to look in the code

- Sections, paragraphs, layout rules: `pdf_extract.py` (`SectionBuilder`, `page_items`)
- Table repair: `pdf_tables.py` (`split_runs`)
- Diagram read and citation: `diagram.py`
- Image input in the adapter: `llm/__init__.py` (`Attachment`), `llm/claude.py` (`to_block`, `user_content`)
- Tests: `tests/test_pdf_extract.py`, `tests/test_diagram.py`, `tests/test_llm.py`

### Architect questions

1. How would you tell that a table was extracted wrong, without looking at the PDF? Which signal does `repaired_cells` use?
2. What information exists only in the Doc 05 diagram? What would a retrieval answer to "what comes after traceability?" look like if the diagram had been skipped?
3. The table repair depends on the order the generator draws text. What would you do if a new PDF came from a different tool and the repair produced garbage?
4. Why send the cropped image without the paragraph under it? What would you lose, and what would you gain, by sending the whole page?
5. The diagram read is checked for shape, not truth. How would you check its truth at scale, say for 200 diagrams?
