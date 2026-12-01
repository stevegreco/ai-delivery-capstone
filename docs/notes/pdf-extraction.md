# PDF extraction: what the corpus looks like and where extraction fails (W4-01)

`uv run extract-pdfs` turns the 8 PDFs in `documents/` into `data/extracted/DOC-NN.json`.
`uv run read-diagram --yes` reads the one diagram into `data/extracted/figures/DOC-05-F1.json`.

## The corpus

| Fact | Detail |
|---|---|
| Generator | ReportLab, same fonts in every file. Real text, no scans, no OCR needed |
| Bookmarks | None. Headings have to be found from font and numbering |
| Pages / sections | 48 pages, 125 numbered sections (8 documents) |
| Tables | One 3-column ruled table in each of DOC-01 to DOC-07; none in DOC-98 |
| Figures | One raster image (1300×220 PNG): DOC-05 §3.3 p4, and the identical image in DOC-01 §3.3 p4 |
| Boilerplate | 82 of 125 sections are "N.N Operational Guidance" with the same 2 paragraphs repeated. 306 paragraphs, 55 distinct |

## Where extraction fails, and what was done

| # | Failure | Where | How it shows | Handling |
|---|---|---|---|---|
| 1 | **Diagram is a picture.** Text extraction gets the caption only; the 7 step names appear nowhere else in the corpus | DOC-05 §3.3 (and DOC-01 §3.3) | Section 3.3 text says "the workflow diagram below" with no steps | Cropped and read with the LLM's image input; stored as steps + edges with a citation and the image's sha256 |
| 2 | **Table text overflows its cell.** The PDF still draws it, into the next column | DOC-02, DOC-05 (3 rows each), DOC-06 (1 row), DOC-07 (1 row) | Cropping by cell border gives `'…no active tes' \| 'tCoverage gap…'` and `'t Ccounrrfelicntt approved version wins'` (two overlapping strings) | Characters assigned to the column where each drawn run starts (`pdf_tables.py`). Repaired cells are listed per table in `repaired_cells` |
| 3 | **Table text duplicated into prose.** Plain line extraction reads table rows as run-on sentences | Every table | `'Failed S1/S2 defect remains openRelease risk review required Normally blocking'` | Lines inside a table's box are dropped from the prose |
| 4 | **Subtitle wraps** and is the same size as a section heading | DOC-05 title page | Would become a section called "decisioning" | Only bold lines that start with a section number are headings; unnumbered bold lines before "1." are the subtitle, joined |
| 5 | **Paragraphs across page breaks.** Nothing in a PDF marks a paragraph; only vertical gaps | All documents | 13 paragraphs were two paragraphs joined (fixed) | Heuristic: at a page break, continue only if the last text did not end a sentence or the new line starts lowercase. A paragraph that ends exactly at a page bottom and is followed by one starting with a number or lowercase word would still be joined |
| 6 | **Running footer** on every page | All pages | "Northstar Commerce - AI Delivery Assurance Capstone Page N" inside sections | Dropped by position (bottom 45pt) |
| 7 | **Preamble line** before the first heading | All documents | "Document status: CURRENT unless otherwise identified" had no section | Kept as `preamble` on the document |

## How to tell a table was extracted wrong

- A cell is empty while its neighbor is unusually long (`'…testCoverage gap must be reviewed' \| ''`).
- A word is cut at a column edge, or letters from two strings interleave (`Ccounrrfelicntt`).
- Two documents carry the same table (DOC-02 and DOC-05) but extract differently.
- The cell-crop result and the drawing-order result disagree: that comparison is how `repaired_cells` is computed.

## Known limits (not handled)

- The layout rules (font sizes, footer zone, cell padding) are measured on this corpus. A PDF from another generator needs them re-measured; the extractor raises an error on an unnumbered bold heading rather than guessing.
- Table repair relies on the generator drawing one cell's text at a time. A PDF that draws text in a different order would need a different approach (or a vision model).
- The diagram read is checked for shape (steps 1..n, edges between real steps), not for truth. Its labels were checked by eye against `figures/DOC-05-F1.png`.
- Boilerplate sections are kept as-is. Whether to drop or deduplicate them is a chunking decision (W4-02).
