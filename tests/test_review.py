"""W5-04: the human review gate. Runs against DATABASE_URL (needs rebuild-db and
index-docs), inside one transaction per test that is rolled back: the
candidates and decisions made here never persist. No LLM calls."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from delivery_assurance.ac_candidate import record_candidate
from delivery_assurance.db import get_engine
from delivery_assurance.grounded_output import record_output
from delivery_assurance.llm.usage import record as record_call
from delivery_assurance.review import ReviewError, approve, edit, gwt_diff, load_state, reject
from delivery_assurance.review_graph import materialize

ME = "Test Reviewer"
P95 = {"given": "the checkout API is under a load test",
       "when": "p95 latency is measured",
       "then": "p95 checkout latency is at most 800 ms"}


@pytest.fixture
def conn():
    with get_engine().connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()


def candidate(conn, *, check="OK", label="TESTABLE", cites=("DOC-06-T1",), gwt=P95,
              questions=()) -> int:
    """A fake AC-0044 candidate with the provenance chain a real one has."""
    call = record_call(conn, provider="fake", model="fake-model", prompt_version="ac-generation@v2",
                       prompt_hash="0" * 64, input_tokens=0, output_tokens=0,
                       cache_read_tokens=0, cache_write_tokens=0, latency_ms=0)
    out = record_output(conn, question="q", retrieval_method="hybrid", k=6,
                        include_archived=False, chunk_ids=list(cites),
                        prompt_version="ac-generation@v2", answer_call_id=call,
                        answer={"candidates": [], "open_questions": list(questions)},
                        citation_problems=[], verdicts=[], status=check)
    return record_candidate(conn, grounded_output_id=out, project="REFERENCE",
                            requirement="REQ-014", source_ac="AC-0044", position=1,
                            cited_chunk_ids=list(cites), check_status=check, problems=[],
                            classifier_label=label, **gwt)


def ac_row(conn, external_id):
    return conn.execute(text("SELECT * FROM acceptance_criterion WHERE external_id = :e"),
                        {"e": external_id}).mappings().one_or_none()


def test_approve_puts_an_ai_approved_ac_in_core_next_to_the_original(conn):
    decision, ac = approve(conn, candidate(conn), ME)
    row = ac_row(conn, ac)
    assert ac.startswith("AC-0044-G")
    assert (row["origin"], row["status"], row["approved_by"], row["review_decision_id"]) == \
        ("AI_APPROVED", "APPROVED", ME, decision)
    assert row["criterion"] == ("Given the checkout API is under a load test, when p95 latency "
                                "is measured, then p95 checkout latency is at most 800 ms.")
    assert (row["model"], row["prompt_version"]) == ("fake-model", "ac-generation@v2")
    assert ac_row(conn, "AC-0044") is not None          # the original stays (D3)
    d = conn.execute(text("SELECT * FROM review_decision WHERE id = :i"), {"i": decision}).mappings().one()
    assert (d["requirement"], d["requirement_version"]) == ("REQ-014", "2.3")   # D8


def test_core_refuses_an_ai_row_without_a_review_decision(conn):
    with pytest.raises(IntegrityError, match="ai_has_review"):
        conn.execute(text("""
            INSERT INTO acceptance_criterion (project_id, external_id, requirement_id, criterion,
                status, origin, model, prompt_version, approved_by, approved_at)
            SELECT project_id, 'AC-SNEAK', requirement_id, 'x', 'APPROVED', 'AI_APPROVED',
                   'm', 'p', 'me', now() FROM acceptance_criterion WHERE external_id = 'AC-0044'"""))


def test_core_refuses_ai_suggested_rows_entirely(conn):
    with pytest.raises(IntegrityError, match="ai_has_review"):
        conn.execute(text("""
            INSERT INTO test_case (project_id, external_id, requirement_id, title, status,
                origin, model, prompt_version, review_decision_id)
            SELECT project_id, 'TC-SNEAK', requirement_id, 'x', 'ACTIVE', 'AI_SUGGESTED',
                   'm', 'p', 1 FROM acceptance_criterion WHERE external_id = 'AC-0044'"""))


def test_blocked_cannot_be_approved(conn):
    with pytest.raises(ReviewError, match="BLOCKED"):
        approve(conn, candidate(conn, check="BLOCKED", label=None), ME, note="looks fine")


def test_flagged_or_not_testable_needs_a_note(conn):
    with pytest.raises(ReviewError, match="needs a note"):
        approve(conn, candidate(conn, check="FLAGGED"), ME)
    with pytest.raises(ReviewError, match="needs a note"):
        approve(conn, candidate(conn, label="AMBIGUOUS"), ME)
    assert approve(conn, candidate(conn, check="FLAGGED"), ME, note="judge missed DOC-06 row 1")


def test_open_questions_need_a_note_even_when_every_check_passed(conn):
    cid = candidate(conn, questions=["Has CR-027 replaced the 800 ms target?"])
    with pytest.raises(ReviewError, match="1 open question"):
        approve(conn, cid, ME)
    assert approve(conn, cid, ME, note="CR-027 owner confirmed 800 ms still applies")


def test_reject_needs_a_reason_and_is_final(conn):
    cid = candidate(conn)
    with pytest.raises(ReviewError, match="reason"):
        reject(conn, cid, ME, note=" ")
    reject(conn, cid, ME, note="duplicates AC-0044-G1")
    with pytest.raises(ReviewError, match="already REJECTED"):
        approve(conn, cid, ME)


def test_edit_with_an_unsourced_number_is_blocked_until_fixed(conn):
    cid = candidate(conn)
    _, problems = edit(conn, cid, ME, then="p95 checkout latency is at most 300 ms")
    assert [p["problem"] for p in problems] == ["UNSOURCED_NUMBER"]
    with pytest.raises(ReviewError, match="BLOCKED"):
        approve(conn, cid, ME, note="tighter target")
    _, problems = edit(conn, cid, ME, then="p95 checkout latency is at most 800 ms, as a percentile")
    assert problems == []
    with pytest.raises(ReviewError, match="edited"):           # edits are never auto-approved
        approve(conn, cid, ME)
    _, ac = approve(conn, cid, ME, note="added percentile wording")
    assert ac_row(conn, ac)["criterion"].endswith("at most 800 ms, as a percentile.")
    assert load_state(conn, cid).status == "APPROVED"


def test_approvals_are_replayed_after_core_is_reloaded(conn):
    _, ac = approve(conn, candidate(conn), ME)
    conn.execute(text("DELETE FROM acceptance_criterion WHERE external_id = :e"), {"e": ac})
    assert materialize(conn) >= 1
    assert ac_row(conn, ac)["origin"] == "AI_APPROVED"
    assert materialize(conn) == 0        # idempotent: nothing added twice


def test_diff_shows_only_the_changed_field():
    diff = gwt_diff(P95, {**P95, "then": "p95 is at most 800 ms"})
    assert "-then: p95 checkout latency is at most 800 ms" in diff
    assert "+then: p95 is at most 800 ms" in diff
    assert not any(line.startswith(("-given", "+given")) for line in diff.splitlines())
    assert gwt_diff(P95, dict(P95)) is None


def test_rebuild_restores_approved_acs(conn):
    from delivery_assurance.rebuild import rebuild
    _, ac = approve(conn, candidate(conn), ME)
    rebuild(conn)                         # drops and reloads core, same transaction
    assert ac_row(conn, ac)["origin"] == "AI_APPROVED"
