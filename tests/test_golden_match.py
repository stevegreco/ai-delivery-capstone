"""W8-05: checking golden matches. Rolled back, no LLM calls."""

import pytest
from sqlalchemy import text

from delivery_assurance.db import get_engine
from delivery_assurance.golden_match import give_verdict, load_runs, save_matches
from delivery_assurance.llm.usage import record as record_call
from delivery_assurance.review import ReviewError
from delivery_assurance.review_decision import ensure_review_tables
from test_review_tests import generated

ME = "Test Reviewer"


@pytest.fixture
def conn():
    with get_engine().connect() as c:
        tx = c.begin()
        ensure_review_tables(c)
        yield c
        tx.rollback()


def scored(conn, missing=False, linked=True):
    """A G-005 run with two items and three tests. Returns (run's call ID, test IDs)."""
    tests = [generated(conn, title=f"Test number {n}") for n in (1, 2, 3)]
    call = record_call(conn, provider="fake", model="fake", prompt_version="golden-test-match@v1",
                       prompt_hash="0" * 64, input_tokens=0, output_tokens=0, cache_read_tokens=0,
                       cache_write_tokens=0, latency_ms=0)
    save_matches(conn, "G-005", call, [("same-key replay", tests[0], "sends it twice"),
                                       ("timeout", None if missing else tests[1], "waits")],
                 tests, linked)
    return call, tests


def run(conn, call):
    [r] = load_runs(conn, call)
    return r


def test_dispute_fails_the_golden_and_keeps_the_original(conn):
    call, _ = scored(conn)
    r = run(conn, call)
    assert (r.original, r.corrected, r.checked) == ("TEST_DRAFT", "TEST_DRAFT", 0)
    give_verdict(conn, r.items[1].match["id"], "DISPUTE", ME, "never times out")
    r = run(conn, call)
    assert (r.original, r.corrected, r.checked) == ("TEST_DRAFT", "TEST_DRAFT_INCOMPLETE", 1)


def test_reassigning_a_missing_item_can_pass_the_golden(conn):
    call, tests = scored(conn, missing=True)
    item = run(conn, call).items[1].match["id"]
    give_verdict(conn, item, "REASSIGN", ME, "it was there all along", tests[2])
    assert run(conn, call).corrected == "TEST_DRAFT"
    # A change of mind is a new row; the newest counts and the first stays.
    give_verdict(conn, item, "AGREE", ME, "no, on reading it again it is missing")
    r = run(conn, call)
    assert r.corrected == "TEST_DRAFT_INCOMPLETE" and len(r.items[1].verdicts) == 2


def test_agreeing_cannot_pass_a_run_with_unapproved_acs(conn):
    call, _ = scored(conn, linked=False)
    for i in run(conn, call).items:
        give_verdict(conn, i.match["id"], "AGREE", ME, "yes")
    assert run(conn, call).corrected == "TEST_DRAFT_INCOMPLETE"


def test_refused_verdicts(conn):
    call, tests = scored(conn, missing=True)
    found, missing = (i.match["id"] for i in run(conn, call).items)
    outsider = generated(conn)
    for match, verdict, reason, test, why in [
        (found, "AGREE", " ", None, "needs a reason"),
        (found, "REASSIGN", "x", None, "choose the test"),
        (found, "REASSIGN", "x", outsider, "not part of this scoring run"),
        (found, "REASSIGN", "x", tests[0], "already the match"),
        (found, "AGREE", "x", tests[1], "only named when you reassign"),
        (missing, "DISPUTE", "x", None, "already marked missing"),
        (found, "MAYBE", "x", None, "choose agree"),
        (-1, "AGREE", "x", None, "not found"),
    ]:
        with pytest.raises(ReviewError, match=why):
            give_verdict(conn, match, verdict, ME, reason, test)
    assert run(conn, call).checked == 0


def test_rebuild_never_drops_matches_or_verdicts(conn):
    from delivery_assurance.models import Base
    assert not {"golden_match", "golden_verdict"} & set(Base.metadata.tables)
    assert conn.execute(text("SELECT to_regclass('golden_verdict')")).scalar()
