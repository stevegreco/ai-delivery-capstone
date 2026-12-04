"""Evidence-pack playground: what a grounded answer would have to work from.

    uv run python learn/play/evidence.py "your question"
    uv run python learn/play/evidence.py --scenario G-027             # a golden question, with its expected docs
    uv run python learn/play/evidence.py --scenario G-003 --archived  # let archived documents in, labelled

Prints the project's own search() results with their citations and full text:
exactly the material an answer step would be given. No LLM call is made.
"""

import argparse

from delivery_assurance.db import get_engine
from delivery_assurance.eval_retrieval import load_queries
from delivery_assurance.retrieval import search


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="?")
    ap.add_argument("--scenario")
    ap.add_argument("--archived", action="store_true")
    ap.add_argument("--k", type=int, default=5)
    a = ap.parse_args()
    with get_engine().connect() as conn:
        expected = None
        question = a.question
        if a.scenario:
            _, question, expected = next(q for q in load_queries(conn) if q[0] == a.scenario)
        hits = search(conn, question, k=a.k, include_archived=a.archived)
    print(f"\nQuestion: {question}")
    if expected:
        print(f"Documents a good answer needs (golden label): {', '.join(sorted(expected))}")
    print(f"\nEvidence pack: top {a.k}, hybrid search"
          f"{', archived allowed' if a.archived else ', current documents only'}\n")
    for i, h in enumerate(hits, start=1):
        print(f"[{i}] {h.citation}")
        print("    " + h.body.replace("\n", "\n    ") + "\n")
    print(f"Words in the pack: {sum(len(h.body.split()) for h in hits)}")
    if expected:
        missing = sorted(expected - {h.document_id for h in hits})
        print(f"Needed documents not in the pack: {', '.join(missing) or 'none'}")
    print()


if __name__ == "__main__":
    main()
