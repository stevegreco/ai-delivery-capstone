"""W4-03/W4-04: search methods and version-aware retrieval, against the real index.

Golden scenario G-003 (VERSIONING) is the W4-04 'done when': a payment-timeout
question must be answered from current documents, and archived DOC-98 (which
allowed an immediate retry) must never appear unless asked for explicitly.
Needs Postgres with rebuild-db run; the module rebuilds doc_chunk itself.
"""

import pytest

from delivery_assurance.db import get_engine
from delivery_assurance.index_docs import build_index
from delivery_assurance.retrieval import METHODS, keyword_search, search

G003 = "What should the system do after a payment timeout during checkout?"
QUERIES = [G003, "Can we release with an open S1 defect?",
           "The source documents disagree. Should the copilot choose the most similar passage?",
           "What changed in checkout validation since the archived version?"]


@pytest.fixture(scope="module")
def conn():
    engine = get_engine()
    with engine.begin() as c:
        build_index(c)
    with engine.connect() as c:
        yield c


def test_g003_default_answer_cites_current_payment_guidance_only(conn):
    hits = search(conn, G003, k=5)
    docs = {h.document_id for h in hits}
    assert {"DOC-01", "DOC-02"} <= docs
    assert "DOC-98" not in docs
    assert all(h.status == "CURRENT" and h.superseded_by is None for h in hits)


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("query", QUERIES)
def test_archived_content_never_appears_by_default(conn, method, query):
    assert all(h.document_id != "DOC-98" for h in search(conn, query, k=20, method=method))


def test_archived_content_is_returned_and_labelled_when_asked_for(conn):
    hits = search(conn, G003, k=5, include_archived=True)
    archived = [h for h in hits if h.document_id == "DOC-98"]
    assert archived, "DOC-98 §2 is the archived retry rule; it should surface when asked"
    assert all(h.status == "ARCHIVED" and h.superseded_by == "DOC-01" for h in archived)
    assert "superseded by DOC-01" in archived[0].citation


def test_an_id_in_the_query_ranks_chunks_containing_it_first(conn):
    # CR-019 appears in one chunk only: the change-request table in DOC-07.
    hits = keyword_search(conn, "What is the release impact of CR-019?", k=3)
    assert hits[0].chunk_id == "DOC-07-T1" and hits[0].score == 1000.0


def test_hits_carry_registry_metadata(conn):
    for h in search(conn, G003, k=5):
        assert h.version and h.status and h.effective_date
