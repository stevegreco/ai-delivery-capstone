"""Do requirements point at real document text? `uv run python -m delivery_assurance.cited_sections`

Each row of requirements.csv cites a document and section, e.g. DOC-01
"Checkout & Cart / Section 2.3". This checks every citation against the
extracted PDFs (W4-01) and the chunks (W4-02), with no LLM:

- MISSING      the section number doesn't exist in that document
- BOILERPLATE  it exists, but holds only the repeated "Operational Guidance" text
- CONTENT      it exists and has text of its own (a prose chunk)

Recorded in docs/notes/data-profile.md and ADR 0005.
"""

import csv
import re
from collections import Counter
from pathlib import Path

from delivery_assurance.chunking import chunk_docs, load_docs, load_figures

REQUIREMENTS = (Path(__file__).parents[2] / "Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset"
                / "data" / "requirements.csv")
SECTION = re.compile(r"Section ([\d.]+)")


def classify() -> list[tuple[str, str, str, str]]:
    """(requirement_id, document_id, section, verdict) for every requirement."""
    docs = load_docs()
    sections = {(d["document_id"], s["number"]) for d in docs for s in d["sections"]}
    content = {(c.document_id, c.section) for c in chunk_docs(docs, load_figures()).chunks
               if c.kind == "prose"}
    out = []
    with REQUIREMENTS.open() as f:
        for row in csv.DictReader(f):
            m = SECTION.search(row["source_section"])
            key = (row["source_document_id"], m.group(1) if m else "")
            verdict = ("CONTENT" if key in content else
                       "BOILERPLATE" if key in sections else "MISSING")
            out.append((row["requirement_id"], *key, verdict))
    return out


def main() -> None:
    rows = classify()
    counts = Counter(v for *_, v in rows)
    print(f"{len(rows)} requirements:", ", ".join(f"{v} {counts[v]}"
                                                  for v in ("CONTENT", "BOILERPLATE", "MISSING")))
    for verdict in ("CONTENT", "BOILERPLATE"):
        cited = sorted({f"{d} §{s}" for _, d, s, v in rows if v == verdict})
        print(f"  {verdict} sections cited: {', '.join(cited) or 'none'}")


if __name__ == "__main__":
    main()
