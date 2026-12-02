# Lesson 03: Retrieval

**Covers:** W4-01 PDF extraction, W4-02 chunking, W4-03 embeddings and hybrid search, W4-04 version-aware retrieval
**Code:** `src/delivery_assurance/pdf_extract.py`, `pdf_tables.py`, `diagram.py`, `llm/`, `chunking.py`, `embed.py`, `index_docs.py`, `retrieval.py`, `eval_retrieval.py` · **Decisions:** [ADR 0003](../adr/0003-llm-provider.md), [ADR 0004](../adr/0004-chunking-and-retrieval.md) · **Notes:** [pdf-extraction.md](../notes/pdf-extraction.md)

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

---

## Part 2: Chunks, search and versions (W4-02 to W4-04)

### What was built

| Command | Output | Cost |
|---|---|---|
| `uv run index-docs` | `doc_chunk` table with 52 chunks (43 prose, 7 table, 2 figure), each with an embedding and a full-text index | Free. Local model |
| `uv run eval-retrieval` | [`eval/results/retrieval-recall.md`](../../eval/results/retrieval-recall.md): recall@3 and @5 per method | Free |
| `search(conn, query)` in `retrieval.py` | Top-k `Hit`s with document, version, status, section, pages and a citation string | Free |

**Chunking (W4-02).** The first look at the extracted text changed the plan. 82 sections are the same "Operational Guidance" block, word for word, and they make up about 75% of the corpus. `find_boilerplate` counts how many sections each paragraph appears in. Any paragraph found in 3 or more is cut and counted, not indexed: 4 paragraphs, 179 copies. What's left is short, distinct sections of 20 to 70 words, so the section is the chunk. Tables become their own chunks with the header repeated on each row. The Doc 05 diagram becomes a chunk in both documents that show it.

**Metadata.** A chunk carries where it came from: document, section, pages and kind. What the document *is* (version, status, effective date) stays in `source_document` and is joined at query time, so the registry stays the only source. The join has no foreign key because `rebuild-db` drops `source_document`. `index-docs` checks the registry instead.

**Search (W4-03).** One query, three ways:

- **Keyword:** Postgres `to_tsvector` / `ts_rank_cd`. Any word can match. An ID such as `CR-019` is matched exactly with a word-boundary regex and ranked first.
- **Vector:** the query is embedded with BGE's query instruction, and chunks are ranked by cosine distance (`<=>` in pgvector).
- **Hybrid:** reciprocal rank fusion. A chunk gets `1 / (60 + rank)` from each list it appears in. Only ranks are used, so a `ts_rank` of 0.4 never has to be compared with a cosine of 0.7.

**Version awareness (W4-04).** `WHERE d.status = 'CURRENT'` runs before ranking. The test that proves why: with the filter off, the G-003 question ("payment timeout during checkout") ranks DOC-98 §2 **first**, and that's the archived rule allowing an immediate retry. With the filter on, DOC-98 can't be a candidate. `include_archived=True` lifts the filter, and each archived hit is labelled `ARCHIVED, superseded by DOC-01`.

### Results

| Method | recall@3 | recall@5 |
|---|---|---|
| keyword | 0.82 | 0.82 |
| vector | 0.85 | 0.95 |
| hybrid | 0.78 | 0.95 |

Keyword search missed G-006 entirely: "how should checkout performance be validated?" shares no words with the NFR text about p95 latency. G-027 is the hard one for every method, because it needs four documents and only 5 chunks are returned. The corpus has almost no IDs (only the `CR-` numbers in DOC-07's table), so the case where keyword search should win didn't come up in these 10 queries.

**Default: hybrid.** It ties vector at k = 5, the depth callers will use, and keeps exact-term and ID matching for queries embeddings blur. Vector's lead at k = 3 is one query out of ten.

### Decisions and the options considered

See [ADR 0004](../adr/0004-chunking-and-retrieval.md). In short:

| Decision | Chosen | Alternative not taken | Why |
|---|---|---|---|
| Chunk unit | Section, table, figure | Fixed-size windows | Boilerplate would be in every window; sections are already small and citable |
| Boilerplate | Detect, count, exclude | Index it | 179 identical copies would dominate both rankings |
| Metadata | Join to the registry | Copy onto chunks | One source of truth; a registry change needs no re-index |
| Embeddings | `fastembed` + BGE-small, local | Voyage AI | Free, no key, repeatable numbers |
| Store | pgvector | numpy | Planned in ADR 0001; keyword and vector search in one SQL store |
| Merge | RRF | Weighted blend | No score normalisation or weight tuning |
| Default method | Hybrid | Vector | Tied at recall@5; hybrid keeps exact-term and ID matching |
| Archived | Filter before ranking | Down-rank after | A down-ranked archived chunk can still win when the current text is a weak match |

### Where to look in the code

- Chunk rules and boilerplate: `chunking.py` (`find_boilerplate`, `chunk_docs`, `render_table`)
- Embedding seam: `embed.py` (`embed_passages`, `embed_query`)
- Table and indexing: `index_docs.py` (`DocChunk`, `build_index`)
- Search and the version filter: `retrieval.py` (`_SELECT`, `keyword_search`, `hybrid_search`)
- Tests: `tests/test_chunking.py`, `tests/test_retrieval.py` (G-003 is `test_g003_default_answer_cites_current_payment_guidance_only`)

### Architect questions

1. What breaks if chunks are too small? Too large? Where on that scale do these sections sit, and why didn't fixed-size windows fit this corpus?
2. Why filter archived documents before ranking instead of down-ranking them after? Give a case where down-ranking fails.
3. When does keyword search beat vectors? Why didn't that show up in the 10 queries, and which queries would you add to test it?
4. RRF ignores the scores and uses only ranks. What does that buy you, and what information does it throw away?
5. `superseded_by` is inferred from `document_type`. What would you need from the registry to make it explicit, and who should own that field?
