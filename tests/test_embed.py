"""W4-03: the embedding seam on its own. No database; runs the local model (free)."""

import ast
import math
from pathlib import Path

from delivery_assurance.embed import DIMENSIONS, embed_passages, embed_query

SRC = Path(__file__).parents[1] / "src" / "delivery_assurance"
QUESTION = "What must happen after a payment timeout before the customer retries?"
ANSWER = "After a payment timeout, the payment state must be reconciled before any retry."
UNRELATED = "Admin actions require step-up authentication and an audit entry."


def dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def test_vectors_have_the_index_size_and_unit_length():
    # Unit length is what makes the dot product equal cosine similarity.
    for v in [embed_query(QUESTION), *embed_passages([ANSWER, UNRELATED])]:
        assert len(v) == DIMENSIONS
        assert math.isclose(math.sqrt(dot(v, v)), 1.0, abs_tol=1e-3)


def test_same_text_gives_the_same_vector():
    # The reason for a local model: recall numbers can't drift between runs.
    a, b = embed_passages([ANSWER]), embed_passages([ANSWER])
    assert a == b
    assert embed_query(QUESTION) == embed_query(QUESTION)


def test_query_and_passage_embeddings_are_not_interchangeable():
    """BGE applies a query instruction to questions only. If embed_query ever
    called passage_embed, these two vectors would be identical."""
    as_query = embed_query(QUESTION)
    as_passage = embed_passages([QUESTION])[0]
    assert dot(as_query, as_passage) < 0.999


def test_a_question_is_closer_to_its_answer_than_to_unrelated_text():
    q = embed_query(QUESTION)
    answer, unrelated = embed_passages([ANSWER, UNRELATED])
    assert dot(q, answer) > dot(q, unrelated) + 0.1


def test_only_the_embedding_seam_imports_fastembed():
    """ADR 0004: same isolation rule as the LLM adapter (ADR 0003)."""
    offenders = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            if any(n.split(".")[0] == "fastembed" for n in names):
                offenders.append(path.relative_to(SRC).as_posix())
    assert set(offenders) == {"embed.py"}
