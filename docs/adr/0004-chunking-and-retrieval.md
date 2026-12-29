# ADR 0004: Chunking, embeddings and version-aware retrieval

- **Status:** Accepted (2026-12-01)
- **Date:** 2026-12-01
- **Decider:** Steve Greco
- **Issues:** W4-02, W4-03, W4-04
- **Builds on:** [ADR 0001](0001-stack.md) (Postgres, pgvector deferred to W4-03), [ADR 0003](0003-llm-provider.md) (provider isolation)

## Context

W4-01 turned the 8 PDFs into JSON sections, tables and one diagram. Retrieval needs chunks with metadata, a way to rank them, and a guarantee that archived DOC-98 never outranks current guidance (use case §6, golden scenarios G-003 and G-029).

The corpus is small and repetitive. 82 of the 125 sections are the same 327-word "Operational Guidance" block, about 75% of all words. Only 55 paragraphs in the corpus are distinct.

## Options considered

| Decision | Options | Chosen |
|---|---|---|
| Chunk unit | Fixed-size token windows with overlap; by section; semantic splitting | **By section.** Plus one chunk per table and one per read figure |
| Boilerplate | Index it; delete it silently; detect, count and exclude | **Exclude** any paragraph repeated in 3+ sections, and report the count |
| Metadata | Copy version/status/date onto every chunk; join to the registry | **Join** `source_document` on the registry ID at query time |
| Storage | JSON only; part of `rebuild-db`; separate table and command | **`doc_chunk` table, built by `index-docs`**, with no foreign key |
| Embedding model | Voyage AI (hosted); `sentence-transformers` (PyTorch); `fastembed` (ONNX) | **`fastembed` with `BAAI/bge-small-en-v1.5`**, 384 dimensions, behind `embed.py` |
| Vector store | numpy in memory; pgvector | **pgvector** (`pgvector/pgvector:pg16` image) |
| Keyword search | Postgres full-text; BM25 library | **Postgres full-text** with OR semantics, plus exact ID matches ranked first |
| Merge | Weighted score blend; reciprocal rank fusion | **RRF, k = 60** |
| Re-ranking | None; cross-encoder after RRF; LLM re-ranker | **None for now** (see Consequences) |
| Archived documents | Down-rank after ranking; filter before ranking; detect intent from the query | **Filter before ranking**; `include_archived=True` lifts it, and hits are labelled with their superseding document |

## Decision

1. **Chunks follow the document's own structure.** Sections are short (20–70 words once boilerplate is cut), so one section is one idea and its section number is the citation. Fixed-size windows would have mixed the boilerplate into nearly every chunk, and every chunk would then look alike to both keyword and vector search.
2. **Tables render each row with its header** (`Risk: …; Expected Control: …`), so a row still makes sense once it's cut out of the page.
3. **Metadata has one source.** Version, status and effective date stay in `source_document` and are joined at query time. There's no foreign key because `rebuild-db` drops and recreates `source_document`. `index-docs` instead refuses any chunk whose document isn't in the registry.
4. **Embeddings run locally.** They're free, need no account or key, and give the same vector every run, so recall numbers don't drift. Only `embed.py` imports `fastembed`, the same seam pattern as ADR 0003.
5. **Hybrid is the default search method.** Vector and hybrid tie at recall@5 (0.95), and callers will take 5 chunks. Hybrid also covers exact-term and ID queries (e.g. Jira keys from Set A in W7) that embeddings blur. Vector is slightly ahead at recall@3 (0.82 vs 0.78), which ten queries can't separate from noise.
6. **Version filtering happens before ranking.** Similarity can't be trusted to rank an archived rule below a current one. With archived documents allowed, DOC-98 §2 (immediate retry after a payment timeout) ranks **first** for G-003. Filtering in SQL means it is never a candidate by default.

## Consequences

- One more Docker image and two Python dependencies: `fastembed` (model downloaded once, about 70 MB) and `pgvector`.
- `index-docs` has to be rerun after `rebuild-db` drops `source_document`, or after the extraction JSON changes.
- `superseded_by` is inferred from the registry as the newest current document of the same `document_type`. That's correct for DOC-98 → DOC-01, but the registry has no explicit supersedes column. A second archived document of another type would need one.
- Recall@5 on 10 golden scenarios is 0.82 (keyword), 0.95 (vector) and 0.95 (hybrid) ([results](https://github.com/stevegreco/ai-delivery-capstone/blob/capstone-one-app/eval/results/retrieval-recall.md)). Ten queries is too few to separate vector from hybrid.
- **Re-ranking is deferred (2026-12-03).** A re-ranker (a model that reads the question and each candidate together) can only re-order what RRF returns, so it improves order, not recall. Recall@5 is already 0.95 and callers take 5 chunks, so order inside that set matters little. Ten golden questions also can't measure a gain. Revisit if any of these happen: a token budget forces fewer than 5 chunks (hybrid recall@3 is 0.78), grounding shows answers citing a weaker chunk while a better one was in the top 5, the evaluation set grows enough to measure a before/after, or the corpus grows to enterprise scale. This corpus has 52 chunks; a real delivery organization's documents would number in the thousands, with many near-duplicate chunks competing for the top 5, which is where re-ranking usually pays off. If added, a local cross-encoder from `fastembed` re-ranks RRF's top 20 down to 5, with no new dependency and no per-question cost.
