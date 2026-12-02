"""The embedding seam (W4-03, ADR 0004). The only module that imports fastembed.

An embedding turns text into a fixed-length vector so that texts with similar
meaning land close together; cosine similarity measures "close". Same idea as
the LLM seam (ADR 0003): callers get plain lists of floats, and swapping to a
hosted model (e.g. Voyage) means rewriting this file only.

Model: BAAI/bge-small-en-v1.5, 384 dimensions, runs locally on the CPU via
ONNX. Free and repeatable: the same text always gives the same vector, so
recall numbers don't drift between runs. Downloaded once (~70 MB) on first use.

BGE models are trained asymmetrically: a short question is embedded with an
instruction in front of it, the passage that answers it without one. We add
the instruction ourselves: fastembed's query_embed does NOT add it for this
model (tests/test_embed.py caught that). The two functions below must not be
mixed up.
"""

from functools import cache
from pathlib import Path

MODEL = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384
CACHE_DIR = Path.home() / ".cache" / "fastembed"  # default is a temp dir the OS may clear
# From the BGE model card: prepended to short queries, never to passages.
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


@cache
def _model():
    from fastembed import TextEmbedding  # imported lazily: loading the model takes ~1s
    return TextEmbedding(MODEL, cache_dir=str(CACHE_DIR))


def embed_passages(texts: list[str]) -> list[list[float]]:
    """Vectors for the things being searched (chunks). Normalized to length 1."""
    return [v.tolist() for v in _model().embed(texts)]


def embed_query(text: str) -> list[float]:
    """Vector for one search query, with the model's query instruction applied."""
    return next(iter(_model().embed([QUERY_INSTRUCTION + text]))).tolist()
