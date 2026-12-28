"""W5-03: the review gate for generated tests. Each test runs in one transaction that is
rolled back, so nothing made here persists. No LLM calls."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from delivery_assurance.db import get_engine
from delivery_assurance.grounded_output import record_output
from delivery_assurance.llm.usage import record as record_call
from delivery_assurance.rebuild import rebuild
from delivery_assurance.review import ReviewError
from delivery_assurance.review_decision import ensure_review_tables
from delivery_assurance.review_graph import materialize_tests, missing_approvals
from delivery_assurance.review_tests import approve_test, edit_test, load_test, reject_test
from delivery_assurance.test_candidate import record_test
from delivery_assurance.traceability import requirement_gaps

ME = "Test Reviewer"


@pytest.fixture
def conn():
    with get_engine().connect() as c:
        tx = c.begin()
        ensure_review_tables(c)
        yield c
        tx.rollback()


def generated(conn, *, check="OK", questions=(), problems=(), status="DRAFT", **changes) -> int:
    """A fake test for AC-0092 (REQ-030) with the provenance chain a real one has."""
    call = record_call(conn, provider="fake", model="fake-model", prompt_version="test-generation@v1",
                       prompt_hash="0" * 64, input_tokens=0, output_tokens=0,
                       cache_read_tokens=0, cache_write_tokens=0, latency_ms=0)
    out = record_output(conn, question="q", retrieval_method="hybrid+api", k=1, include_archived=False,
                        chunk_ids=["AC-0092"], prompt_version="test-generation@v1", answer_call_id=call,
                        answer={"tests": [], "open_questions": list(questions)},
                        citation_problems=[], verdicts=[], status=check)
    fields = dict(requirement="REQ-030", source_ac="AC-0092", title="Replay creates no second charge",
                  test_type="NEGATIVE", preconditions="an authorized payment exists",
                  steps=["Submit the request", "Submit it again"],
                  expected_result="the existing payment is returned", endpoint="API-003",
                  expected_status=200, test_values=[], cited_ids=["AC-0092", "DOC-06-T1", "API-003"])
    return record_test(conn, grounded_output_id=out, project="REFERENCE", position=1,
                       check_status=check, problems=list(problems), status=status, **fields | changes)


def core(conn, table, external_id):
    return conn.execute(text(f"SELECT * FROM {table} WHERE external_id = :e"),
                        {"e": external_id}).mappings().one_or_none()


def test_approval_creates_an_active_test_and_its_trace_link(conn):
    decision, tc = approve_test(conn, generated(conn), ME)
    test, link = core(conn, "test_case", tc), core(conn, "trace_link", tc.replace("TC", "TR"))
    assert (test["origin"], test["status"], test["approved_by"]) == ("AI_APPROVED", "ACTIVE", ME)
    assert test["steps"] == "1. Submit the request; 2. Submit it again"
    assert test["expected_result"] == "the existing payment is returned (HTTP 200 from API-003)"
    assert test["review_decision_id"] == link["review_decision_id"] == decision
    assert link["test_case_id"] == test["id"]
    assert link["acceptance_criterion_id"] == core(conn, "acceptance_criterion", "AC-0092")["id"]


def test_approval_closes_a_coverage_gap_and_a_draft_does_not(conn):
    def is_gap():
        return "REQ-059" in {r["requirement"] for r in requirement_gaps(conn)}
    conn.execute(text("DELETE FROM trace_link WHERE origin <> 'HUMAN'"))
    tid = generated(conn, requirement="REQ-059", source_ac="AC-0185")
    assert is_gap()
    approve_test(conn, tid, ME)
    assert not is_gap()


def test_placeholder_in_the_expected_result_blocks_approval_until_edited(conn):
    tid = generated(conn, expected_result="the request is refused with <error code>")
    with pytest.raises(ReviewError, match="no way to tell pass from fail"):
        approve_test(conn, tid, ME, note="fine")
    edit_test(conn, tid, ME, expected_result="the request is refused")
    with pytest.raises(ReviewError, match="edited"):
        approve_test(conn, tid, ME)
    assert approve_test(conn, tid, ME, note="the code isn't documented; refusal is the rule")


def test_note_is_needed_for_input_placeholders_flags_and_open_questions(conn):
    for changes, reason in (({"steps": ["Send <other amount>"]}, "setup or steps"),
                            ({"check": "FLAGGED"}, "FLAGGED"), ({"questions": ["When is 409 used?"]}, "1 open")):
        tid = generated(conn, **changes)
        with pytest.raises(ReviewError, match=reason):
            approve_test(conn, tid, ME)
        assert approve_test(conn, tid, ME, note="settled with the owner")


def test_edit_is_rechecked_every_time(conn):
    bad = {"problem": "BAD_VALUE", "detail": "x = 600 ms (DERIVED) is not one step from 500 ms"}
    tid = generated(conn, check="BLOCKED", problems=[bad], test_values=[
        {"name": "x", "value": "600 ms", "source": "DERIVED", "cite": "DOC-06-T1", "limit": "500 ms"}])
    for wording in ("600 ms is too slow", "600 ms is a miss"):     # a second edit can't launder it
        assert [p["problem"] for p in edit_test(conn, tid, ME, expected_result=wording)[1]] == ["UNSOURCED_NUMBER"]
    assert [p["problem"] for p in edit_test(conn, tid, ME, expected_result="refused",
                                            steps=["POST /api/v2/nope"])[1]] == ["UNKNOWN_ENDPOINT"]
    assert edit_test(conn, tid, ME, steps=["POST /api/v2/payments/authorize"],
                     expected_result="500 ms or less")[1] == []
    assert load_test(conn, tid).check_status == "EDITED"


def test_blocked_rejected_and_eval_tests_cannot_be_approved(conn):
    with pytest.raises(ReviewError, match="BLOCKED"):
        approve_test(conn, generated(conn, check="BLOCKED"), ME, note="x")
    with pytest.raises(ReviewError, match="EVAL"):
        approve_test(conn, generated(conn, status="EVAL"), ME, note="x")
    tid = generated(conn)
    with pytest.raises(ReviewError, match="reason"):
        reject_test(conn, tid, ME, note="")
    reject_test(conn, tid, ME, note="duplicate")
    with pytest.raises(ReviewError, match="REJECTED"):
        approve_test(conn, tid, ME)


def test_rebuild_restores_the_test_and_its_link(conn):
    _, tc = approve_test(conn, generated(conn), ME)
    rebuild(conn)
    assert core(conn, "test_case", tc) and core(conn, "trace_link", tc.replace("TC", "TR"))
    assert materialize_tests(conn) == 0                          # nothing added twice


def test_a_test_whose_ac_lost_approval_is_reported_not_restored(conn):
    decision, tc = approve_test(conn, generated(conn), ME)
    conn.execute(text("DELETE FROM trace_link WHERE review_decision_id = :d"), {"d": decision})
    conn.execute(text("DELETE FROM test_case WHERE review_decision_id = :d"), {"d": decision})
    conn.execute(text("UPDATE acceptance_criterion SET status = 'DRAFT' WHERE external_id = 'AC-0092'"))
    assert materialize_tests(conn) == 0
    assert (decision, tc, "REQ-030") in [tuple(r) for r in missing_approvals(conn)]


def test_a_decision_names_exactly_one_item(conn):
    tid = generated(conn)
    with pytest.raises(IntegrityError, match="one_item"):
        conn.execute(text("""INSERT INTO review_decision (item_type, test_candidate_id, action,
            reviewer, before, note, check_status, requirement)
            VALUES ('ac_candidate', :t, 'REJECT', 'x', '{}', 'x', 'OK', 'REQ-030')"""), {"t": tid})


def test_a_w5_04_table_is_upgraded_in_place(conn):
    conn.execute(text("DELETE FROM trace_link WHERE origin <> 'HUMAN'"))
    conn.execute(text("DELETE FROM test_case WHERE origin <> 'HUMAN'"))
    conn.execute(text("DELETE FROM review_decision WHERE test_candidate_id IS NOT NULL"))
    for ddl in ("DROP CONSTRAINT ck_review_decision_one_item", "DROP COLUMN test_candidate_id",
                "ALTER COLUMN candidate_id SET NOT NULL"):
        conn.execute(text(f"ALTER TABLE review_decision {ddl}"))
    before = conn.execute(text("SELECT id, candidate_id, note FROM review_decision ORDER BY id")).all()
    ensure_review_tables(conn)
    assert conn.execute(text("SELECT id, candidate_id, note FROM review_decision ORDER BY id")).all() == before
    assert approve_test(conn, generated(conn), ME)
