"""Chunking playground: see how the PDFs become chunks, and test the alternative.

    uv run python learn/play/chunking.py                  # what chunk_docs produces, boilerplate stats
    uv run python learn/play/chunking.py --show DOC-06-T1 # one chunk exactly as search sees it
    uv run python learn/play/chunking.py --compare        # sections vs fixed-size windows, scored

--compare cuts the same documents into fixed-size word windows with overlap
(the common default), embeds both chunkings with the project's own local
model (free, about a minute), and scores each with the project's recall@5
over the ten golden questions. Vector search only, current documents only,
all in memory: the real index is not touched.
"""

import argparse
import statistics

from delivery_assurance.chunking import (chunk_docs, find_boilerplate, load_docs, load_figures,
                                         render_table)
from delivery_assurance.db import get_engine
from delivery_assurance.embed import embed_passages, embed_query
from delivery_assurance.eval_retrieval import load_queries, recall

ARCHIVED = {"DOC-98"}


def doc_text(d: dict, drop=frozenset()) -> list[str]:
    """A document's paragraphs and rendered tables in page order, minus paragraphs in drop."""
    out = [p for p in d["preamble"] if p not in drop]
    for s in d["sections"]:
        out += [p for p in s["paragraphs"] if p not in drop]
        out += [render_table(t) for t in s["tables"]]
    return out


def summary(docs, cs) -> None:
    boiler = find_boilerplate(docs)
    words = lambda t: len(t.split())
    prose = lambda d: d["preamble"] + [p for s in d["sections"] for p in s["paragraphs"]]
    all_words = sum(words(p) for d in docs for p in prose(d))
    kept_words = sum(words(p) for d in docs for p in prose(d) if p not in boiler)
    print(f"\n{len(docs)} documents, {sum(len(d['sections']) for d in docs)} sections,"
          f" {all_words:,} words of prose")
    for p, n in sorted(boiler.items(), key=lambda x: -x[1]):
        print(f"  boilerplate: {words(p)}-word paragraph, in {n} sections: {p[:60]}…")
    print(f"  prose words left after removing boilerplate: {kept_words:,}"
          f" ({kept_words / all_words:.0%} of the total)")
    kinds = {}
    for c in cs.chunks:
        kinds.setdefault(c.kind, []).append(words(c.body))
    print(f"\n{len(cs.chunks)} chunks:")
    for k, ws in kinds.items():
        print(f"  {k:<7} {len(ws):>3}   body words: median {statistics.median(ws):.0f},"
              f" min {min(ws)}, max {max(ws)}")
    print()


def windows(docs, size: int, overlap: int, drop=frozenset()) -> list[tuple[str, str]]:
    """Fixed-size word windows over each current document's full text."""
    out = []
    for d in docs:
        if d["document_id"] in ARCHIVED:
            continue
        ws = " ".join(doc_text(d, drop)).split()
        for start in range(0, max(len(ws) - overlap, 1), size - overlap):
            out.append((d["document_id"], " ".join(ws[start:start + size])))
    return out


def score(name, units, queries) -> None:
    vecs = embed_passages([t for _, t in units])
    marks, words = [], []
    for _, q, exp in queries:
        qv = embed_query(q)
        ranked = sorted(range(len(units)), key=lambda i: -sum(a * b for a, b in zip(qv, vecs[i])))
        marks.append(recall([units[i][0] for i in ranked[:5]], exp))
        words.append(sum(len(units[i][1].split()) for i in ranked[:5]))
    print(f"  {name:<44} {len(units):>4} chunks   recall@5 = {sum(marks) / len(marks):.2f}"
          f"   words in top 5 = {sum(words) / len(words):,.0f}")


def compare(docs, cs) -> None:
    with get_engine().connect() as conn:
        queries = load_queries(conn)
    print(f"\nVector search, recall@5 over {len(queries)} golden questions"
          f" ({', '.join(s for s, _, _ in queries)}):\n")
    current = [c for c in cs.chunks if c.document_id not in ARCHIVED]
    score("ours: sections and tables, boilerplate cut", [(c.document_id, c.search_text) for c in current],
          queries)
    noisy = [(d["document_id"], f"{d['title']} | {d['document_id']} §{s['number']} {s['title']}\n"
              + "\n\n".join(s["paragraphs"]))
             for d in docs if d["document_id"] not in ARCHIVED for s in d["sections"] if s["paragraphs"]]
    noisy += [(c.document_id, c.search_text) for c in current if c.kind != "prose"]
    score("same sections, boilerplate kept in", noisy, queries)
    for size, overlap in ((200, 50), (100, 25)):
        score(f"fixed windows {size} words, {overlap} overlap", windows(docs, size, overlap), queries)
    boiler = frozenset(find_boilerplate(docs))
    score("fixed windows 50/10, boilerplate cut", windows(docs, 50, 10, boiler), queries)
    print()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", metavar="CHUNK_ID")
    ap.add_argument("--compare", action="store_true")
    a = ap.parse_args()
    docs = load_docs()
    cs = chunk_docs(docs, load_figures())
    if a.show:
        c = next(c for c in cs.chunks if c.chunk_id == a.show)
        print(f"\n{c.chunk_id} ({c.kind}, pages {c.page_start}-{c.page_end})\n\n{c.search_text}\n")
    elif a.compare:
        compare(docs, cs)
    else:
        summary(docs, cs)


if __name__ == "__main__":
    main()
