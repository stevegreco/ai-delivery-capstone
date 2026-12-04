"""Keyword-search playground: see what Postgres full-text search does with your text.

    uv run python learn/play/keywords.py "your question" "sentence A" "sentence B" ...

Shows the question as Postgres reads it (AND and OR versions), each sentence's
stemmed words, whether it matches, and its rank. Same functions and settings
as retrieval.py's keyword_search, run on your sentences instead of the index.
"""

import sys

from sqlalchemy import text

from delivery_assurance.db import get_engine

OR_QUERY = "replace(plainto_tsquery('english', :q)::text, '&', '|')::tsquery"


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit('Usage: kw_play.py "question" "sentence A" "sentence B" ...')
    question, sentences = sys.argv[1], sys.argv[2:]
    with get_engine().connect() as conn:
        one = lambda sql, **p: conn.execute(text(sql), p).scalar_one()
        print(f"\nQuestion: {question}")
        print(f"  as stems (AND, Postgres default): {one('SELECT plainto_tsquery(:l, :q)::text', l='english', q=question)}")
        print(f"  as stems (OR, what we use):       {one(f'SELECT {OR_QUERY}::text', q=question)}\n")
        rows = []
        for s in sentences:
            r = conn.execute(text(f"""
                SELECT to_tsvector('english', :s)::text,
                       to_tsvector('english', :s) @@ plainto_tsquery('english', :q),
                       to_tsvector('english', :s) @@ {OR_QUERY},
                       ts_rank_cd(to_tsvector('english', :s), {OR_QUERY})"""),
                {"s": s, "q": question}).one()
            rows.append((r[3], s, r[0], r[1], r[2]))
        for rank, s, vec, and_hit, or_hit in sorted(rows, reverse=True):
            print(f"  rank {rank:.2f}  AND:{'yes' if and_hit else 'no ':<3}  OR:{'yes' if or_hit else 'no ':<3}  {s}")
            print(f"             stems: {vec}")
        print()


if __name__ == "__main__":
    main()
