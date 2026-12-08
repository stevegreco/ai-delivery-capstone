"""Grounded answers with checked citations (W5-01).

    from delivery_assurance.grounding import build_pack
    pack = build_pack(conn, "What happens after a payment timeout?")

The flow (decisions made 2026-12-08, see the W5-01 walkthrough):

1. Pack     search() results, numbered [1]..[k]. Archived text stays out unless
            the caller passes include_archived (history questions only); when
            allowed in, its citation says what superseded it.
2. Answer   one model call. The reply is JSON: claims, one sentence each, every
            claim citing pack numbers; plus not_covered for what the pack lacks.
3. Check    deterministic: every claim cites something, every number exists.
            A failure BLOCKS the answer.
4. Judge    one more call: does the cited text support each claim? A "no"
            FLAGS the answer.
5. Record   the answer, the pack's chunk IDs and both llm_call ids are stored,
            so every output traces back to how it was produced.

The model only ever writes pack numbers. Code maps a number to a chunk ID, so the
model can't invent a plausible-looking chunk ID.
"""

from dataclasses import dataclass

from sqlalchemy import Connection

from delivery_assurance.retrieval import Hit, search


@dataclass(frozen=True)
class EvidencePack:
    """What the model is allowed to say things from, plus how it was retrieved."""
    question: str
    hits: tuple[Hit, ...]
    method: str
    k: int
    include_archived: bool

    @property
    def chunk_ids(self) -> list[str]:
        """In pack order: chunk_ids[n - 1] is what citation [n] means."""
        return [h.chunk_id for h in self.hits]

    def has(self, n: int) -> bool:
        return 1 <= n <= len(self.hits)

    def hit(self, n: int) -> Hit:
        if not self.has(n):
            raise KeyError(f"[{n}] is not in the pack (1..{len(self.hits)})")
        return self.hits[n - 1]

    def render(self) -> str:
        """The pack as the model sees it: number, citation, full text."""
        if not self.hits:
            return "(the search found nothing)"
        return "\n\n".join(f"[{n}] {h.citation}\n{h.body}"
                           for n, h in enumerate(self.hits, start=1))


def build_pack(conn: Connection, question: str, k: int = 5, method: str = "hybrid",
               include_archived: bool = False) -> EvidencePack:
    hits = search(conn, question, k=k, method=method, include_archived=include_archived)
    return EvidencePack(question, tuple(hits), method, k, include_archived)
