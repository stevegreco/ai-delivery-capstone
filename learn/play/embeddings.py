"""Embedding playground: compare one question with any sentences you like.

    uv run python learn/play/embeddings.py "your question" "sentence A" "sentence B" ...

Uses the project's own embed.py (the same model the search uses), prints each
sentence's similarity to the question, highest first, with a bar.
"""

import sys

from delivery_assurance.embed import embed_passages, embed_query


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit('Usage: embed_play.py "question" "sentence A" "sentence B" ...')
    question, sentences = sys.argv[1], sys.argv[2:]
    q = embed_query(question)
    vectors = embed_passages(sentences)
    print(f"\nQuestion: {question}")
    print(f"Its vector has {len(q)} numbers. First five: {[round(x, 3) for x in q[:5]]}\n")
    scored = sorted(((sum(a * b for a, b in zip(q, v)), s) for v, s in zip(vectors, sentences)),
                    reverse=True)
    for score, s in scored:
        bar = "█" * round(max(score - 0.3, 0) * 40)  # bar starts at 0.3 so differences show
        print(f"  {score:.3f}  {bar:<28} {s}")
    print()


if __name__ == "__main__":
    main()
