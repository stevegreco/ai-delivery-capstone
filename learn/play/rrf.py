"""RRF playground: watch two rankings become one, on the real index.

    uv run python learn/play/rrf.py "your question"
    uv run python learn/play/rrf.py "your question" --k 1        # try other RRF constants
    uv run python learn/play/rrf.py "your question" --archived   # lift the version filter

Runs the project's own keyword_search and vector_search, then shows each
chunk's rank in both lists, its RRF vote from each, and the merged order.
For comparison it also ranks by simply adding the two raw scores, which is
what RRF avoids. At --k 60 the merged order is checked against hybrid_search.
"""

import argparse

from delivery_assurance.db import get_engine
from delivery_assurance.retrieval import (CANDIDATES, RRF_K, hybrid_search, keyword_search,
                                          vector_search)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--k", type=float, default=RRF_K, help="RRF constant (ours: 60)")
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--archived", action="store_true")
    a = ap.parse_args()

    with get_engine().connect() as conn:
        kw = keyword_search(conn, a.question, CANDIDATES, a.archived)
        vec = vector_search(conn, a.question, CANDIDATES, a.archived)
        hybrid = [h.chunk_id for h in hybrid_search(conn, a.question, 5, a.archived)]

    kw_rank = {h.chunk_id: (i, h.score) for i, h in enumerate(kw, start=1)}
    vec_rank = {h.chunk_id: (i, h.score) for i, h in enumerate(vec, start=1)}
    rows = []
    for cid in kw_rank.keys() | vec_rank.keys():
        kr, ks = kw_rank.get(cid, (None, 0.0)); ks = float(ks)
        vr, vs = vec_rank.get(cid, (None, 0.0)); vs = float(vs)
        kv = 1 / (a.k + kr) if kr else 0.0
        vv = 1 / (a.k + vr) if vr else 0.0
        rows.append(dict(cid=cid, kr=kr, ks=ks, vr=vr, vs=vs, kv=kv, vv=vv, rrf=kv + vv, raw=ks + vs))
    by_rrf = sorted(rows, key=lambda r: (-r["rrf"], r["cid"]))
    by_raw = sorted(rows, key=lambda r: (-r["raw"], r["cid"]))

    print(f"\nQuestion: {a.question}   (RRF k = {a.k:g}{', archived allowed' if a.archived else ''})\n")
    print(f"  {'#':>2}  {'chunk':<12} {'kw rank':>7} {'kw score':>8}  {'vec rank':>8} {'cosine':>6}"
          f"   {'1/(k+kw)':>8} + {'1/(k+vec)':>9} = {'RRF':>7}")
    for i, r in enumerate(by_rrf[:a.top], start=1):
        kr = r["kr"] or "-"
        vr = r["vr"] or "-"
        print(f"  {i:>2}  {r['cid']:<12} {kr:>7} {r['ks']:>8.2f}  {vr:>8} {r['vs']:>6.3f}"
              f"   {r['kv']:>8.5f} + {r['vv']:>9.5f} = {r['rrf']:>7.5f}")
    print("\n  If you just added the raw scores (keyword score + cosine) instead:")
    print("   ", ", ".join(f"{r['cid']} ({r['raw']:.2f})" for r in by_raw[:5]))
    if a.k == RRF_K:
        same = [r["cid"] for r in by_rrf[:5]] == hybrid
        print(f"\n  Matches hybrid_search's top 5: {'yes' if same else 'NO: ' + ', '.join(hybrid)}")
    print()


if __name__ == "__main__":
    main()
