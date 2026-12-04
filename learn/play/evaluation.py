"""Evaluation playground: see how recall@k is scored, one question or all of them.

    uv run python learn/play/evaluation.py                          # every method, k = 1..10
    uv run python learn/play/evaluation.py --scenario G-027          # one question, chunk by chunk
    uv run python learn/play/evaluation.py --scenario G-027 --method keyword --k 3

Uses the project's own eval_retrieval.py (same golden questions, same expected
documents, same recall function) and the real search methods. Besides recall it
prints two other ways to score the same results, for comparison: micro recall
(pool all expected documents instead of averaging per question) and MRR
(how high the first correct document sits).
"""

import argparse

from delivery_assurance.db import get_engine
from delivery_assurance.eval_retrieval import load_queries, recall
from delivery_assurance.retrieval import METHODS

MAX_K = 10


def one_scenario(conn, queries, sid: str, method: str, k: int) -> None:
    _, question, expected = next(q for q in queries if q[0] == sid)
    hits = METHODS[method](conn, question, k=k)
    print(f"\n{sid}: {question}\nExpected documents: {', '.join(sorted(expected))}"
          f"   (method {method}, top {k})\n")
    for i, h in enumerate(hits, start=1):
        mark = "✓" if h.document_id in expected else " "
        print(f"  {i:>2}  {mark} {h.chunk_id:<12} from {h.document_id}")
    found = [h.document_id for h in hits]
    print(f"\n  Found {len(expected & set(found))} of {len(expected)} expected documents"
          f" → recall@{k} = {recall(found, expected):.2f}")
    missed = sorted(expected - set(found))
    if missed:
        print(f"  Missed: {', '.join(missed)}")
    print()


def all_scenarios(conn, queries) -> None:
    found = {(sid, m): [h.document_id for h in fn(conn, q, k=MAX_K)]
             for sid, q, _ in queries for m, fn in METHODS.items()}
    print(f"\nMean recall@k over {len(queries)} golden questions (each question counts equally)\n")
    print(f"  {'k':>3}  " + "  ".join(f"{m:>7}" for m in METHODS))
    for k in range(1, MAX_K + 1):
        row = [sum(recall(found[sid, m][:k], exp) for sid, _, exp in queries) / len(queries)
               for m in METHODS]
        print(f"  {k:>3}  " + "  ".join(f"{v:>7.2f}" for v in row))

    total = sum(len(exp) for _, _, exp in queries)
    print(f"\nOther ways to score the top 5 ({total} expected documents in all):\n")
    print(f"  {'method':<8} {'mean recall':>11} {'micro recall':>13} {'MRR':>6}")
    for m in METHODS:
        macro = sum(recall(found[sid, m][:5], exp) for sid, _, exp in queries) / len(queries)
        micro = sum(len(exp & set(found[sid, m][:5])) for sid, _, exp in queries) / total
        rr = []
        for sid, _, exp in queries:
            first = next((i for i, d in enumerate(found[sid, m][:5], start=1) if d in exp), None)
            rr.append(1 / first if first else 0.0)
        print(f"  {m:<8} {macro:>11.2f} {micro:>13.2f} {sum(rr) / len(rr):>6.2f}")
    print()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", help="e.g. G-027; omit for the summary over all questions")
    ap.add_argument("--method", default="hybrid", choices=list(METHODS))
    ap.add_argument("--k", type=int, default=5)
    a = ap.parse_args()
    with get_engine().connect() as conn:
        queries = load_queries(conn)
        if a.scenario:
            one_scenario(conn, queries, a.scenario, a.method, a.k)
        else:
            all_scenarios(conn, queries)


if __name__ == "__main__":
    main()
