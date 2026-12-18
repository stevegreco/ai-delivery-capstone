"""Search the indexed chunks: keyword, vector and hybrid (W4-03), version-aware (W4-04).

    from delivery_assurance.retrieval import search
    hits = search(conn, "What happens after a payment timeout?", k=5)

Three ranking methods, one filter:

- keyword: Postgres full-text search. Any query word may match (OR), ranked by
  ts_rank_cd. An ID in the query (REQ-042, DOC-05, AC-0044) is matched exactly
  and ranked first: stemming and embeddings both blur IDs.
- vector: cosine distance between the query embedding and each chunk's (pgvector `<=>`).
- hybrid: reciprocal rank fusion (RRF). Each method votes 1 / (RRF_K + rank) for
  every chunk it returned; votes are summed. Only ranks are used, so the two
  methods' scores never need to be put on the same scale.

Version awareness (W4-04) is a filter applied BEFORE ranking: by default only
documents whose registry status is CURRENT are searched, so archived text
can't win on similarity. include_archived=True lifts the filter for questions
like "what changed since v1?"; archived hits are then labelled with the
current document that supersedes them (same document_type in the registry).
"""

import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Connection, text

from delivery_assurance.embed import MODEL, embed_query

RRF_K = 60          # standard constant from the RRF paper; dampens the weight of rank 1
CANDIDATES = 20     # how deep each method's list goes before fusion
ID_PATTERN = re.compile(r"\b[A-Z]{2,4}-\d{2,4}\b")

_SELECT = """
    SELECT c.chunk_id, c.document_id, c.section, c.section_title, c.kind,
           c.page_start, c.page_end, c.body, d.version, d.status, d.effective_date,
           (SELECT cur.external_id FROM source_document cur
             WHERE d.status <> 'CURRENT' AND cur.status = 'CURRENT'
               AND cur.document_type = d.document_type
             ORDER BY cur.effective_date DESC LIMIT 1) AS superseded_by,
           {score} AS score
    FROM doc_chunk c JOIN source_document d ON d.external_id = c.document_id
    WHERE (:include_archived OR d.status = 'CURRENT')
      AND (CAST(:document_id AS text) IS NULL OR c.document_id = :document_id)
      AND (CAST(:kind AS text) IS NULL OR c.kind = :kind) {extra}
    ORDER BY score {order}, c.chunk_id LIMIT :limit  -- chunk_id breaks ties, so ranks repeat
"""


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    document_id: str
    section: str
    section_title: str
    kind: str
    page_start: int
    page_end: int
    body: str
    version: str
    status: str
    effective_date: date
    superseded_by: str | None  # set only on non-CURRENT hits
    score: float

    @property
    def citation(self) -> str:
        pages = f"p.{self.page_start}" + (f"-{self.page_end}" if self.page_end != self.page_start else "")
        tag = f", {self.status}, superseded by {self.superseded_by}" if self.status != "CURRENT" else ""
        return f"{self.document_id} v{self.version} §{self.section} {pages} [{self.chunk_id}{tag}]"


def _run(conn: Connection, score: str, order: str, params: dict, extra: str = "") -> list[Hit]:
    sql = _SELECT.format(score=score, order=order, extra=extra)
    params = {"document_id": None, "kind": None, **params}
    return [Hit(*row) for row in conn.execute(text(sql), params)]


def keyword_search(conn: Connection, query: str, k: int = CANDIDATES,
                   include_archived: bool = False, **within) -> list[Hit]:
    base = {"include_archived": include_archived, "limit": k, **within}
    ids = ID_PATTERN.findall(query)
    exact = _run(conn, "1000.0", "DESC", {**base, "ids": ids},
                 "AND c.search_text ~ ANY(SELECT '\\m' || unnest(CAST(:ids AS text[])) || '\\M')"
                 ) if ids else []
    # plainto_tsquery ANDs every word; swap & for | so any word can match.
    tsq = "replace(plainto_tsquery('english', :q)::text, '&', '|')::tsquery"
    ranked = _run(conn, f"ts_rank_cd(c.tsv, {tsq})", "DESC", {**base, "q": query},
                  f"AND c.tsv @@ {tsq}")
    seen = {h.chunk_id for h in exact}
    return (exact + [h for h in ranked if h.chunk_id not in seen])[:k]


class IndexModelMismatch(RuntimeError):
    """The index was embedded with a different model than the one embedding the query."""


def check_index_model(conn: Connection) -> None:
    """Vectors from two models live in unrelated spaces: comparing them gives
    plausible-looking scores that mean nothing. Fail loudly instead."""
    models = set(conn.execute(text("SELECT DISTINCT embedding_model FROM doc_chunk")).scalars())
    if models != {MODEL}:
        raise IndexModelMismatch(
            f"doc_chunk was embedded with {sorted(models)}, queries use {MODEL}. Run index-docs.")


def vector_search(conn: Connection, query: str, k: int = CANDIDATES,
                  include_archived: bool = False, **within) -> list[Hit]:
    check_index_model(conn)
    vec = str(embed_query(query))
    # <=> is cosine DISTANCE (0 = same direction); report similarity = 1 - distance.
    hits = _run(conn, "(c.embedding <=> CAST(:vec AS vector))", "ASC",
                {"include_archived": include_archived, "limit": k, "vec": vec, **within})
    return [Hit(**{**h.__dict__, "score": 1 - h.score}) for h in hits]


def hybrid_search(conn: Connection, query: str, k: int = 5,
                  include_archived: bool = False, **within) -> list[Hit]:
    lists = [keyword_search(conn, query, CANDIDATES, include_archived, **within),
             vector_search(conn, query, CANDIDATES, include_archived, **within)]
    votes: dict[str, float] = {}
    by_id: dict[str, Hit] = {}
    for hits in lists:
        for rank, h in enumerate(hits, start=1):
            votes[h.chunk_id] = votes.get(h.chunk_id, 0.0) + 1 / (RRF_K + rank)
            by_id.setdefault(h.chunk_id, h)
    best = sorted(votes, key=votes.get, reverse=True)[:k]
    return [Hit(**{**by_id[c].__dict__, "score": votes[c]}) for c in best]


METHODS = {"keyword": keyword_search, "vector": vector_search, "hybrid": hybrid_search}


def search(conn: Connection, query: str, k: int = 5, method: str = "hybrid",
           include_archived: bool = False, document_id: str | None = None,
           kind: str | None = None) -> list[Hit]:
    """The default entry point. Hybrid + current documents only unless asked otherwise.
    document_id / kind narrow the search to one document or chunk kind ('prose', 'table')
    before ranking, like the archive filter (W6-01 cites Doc 07 prose this way)."""
    return METHODS[method](conn, query, k=k, include_archived=include_archived,
                           document_id=document_id, kind=kind)
