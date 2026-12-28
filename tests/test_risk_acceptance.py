"""W6-02 D2/D3: documented risk acceptances and the READY_WITH_RISK decision.

Every acceptance here is made in a transaction that is rolled back: no test leaves one behind,
and none is recorded under a real person's name.
"""

from contextlib import contextmanager

import pytest
from sqlalchemy import text

from delivery_assurance.db import get_engine
from delivery_assurance.readiness import apply_acceptances, assess, decide
from delivery_assurance.risk_acceptance import AcceptanceError, record

WHO = "Test Fixture"


@contextmanager
def undone():
    with get_engine().connect() as conn:
        tx = conn.begin()
        try:
            yield conn
        finally:
            tx.rollback()


def accept(conn, release, rule, item, **kw):
    return record(conn, release, rule, item, accepted_by=WHO, reason="test fixture", **kw)


def test_the_ladder_puts_accepted_risk_below_review():
    assert decide([{"impact": "ACCEPTED_RISK"}, {"impact": "INFO"}]) == "READY_WITH_RISK"
    assert decide([{"impact": "ACCEPTED_RISK"}, {"impact": "REVIEW_REQUIRED"}]) == "REVIEW_REQUIRED"
    assert decide([{"impact": "ACCEPTED_RISK"}, {"impact": "BLOCKED"}]) == "BLOCKED"


def test_an_acceptance_only_covers_an_acceptable_rule():
    # Even if a row somehow named an S1, apply_acceptances leaves it alone.
    reasons = [{"rule": "OPEN_S1_DEFECT", "item": "DEF-1", "impact": "BLOCKED", "detail": "", "evidence": []}]
    apply_acceptances(reasons, {("OPEN_S1_DEFECT", "DEF-1"): {"id": 1}})
    assert reasons[0]["impact"] == "BLOCKED"


def test_accepted_s2_is_shown_as_a_reason_with_who_and_why():
    with undone() as conn:
        ra = accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038")
        result = assess(conn, "R27.01")
    accepted = [r for r in result.reasons if r["impact"] == "ACCEPTED_RISK"]
    assert [(r["rule"], r["item"]) for r in accepted] == [("OPEN_S2_DEFECT", "DEF-0038")]
    assert accepted[0]["evidence"][-1] == f"RA-{ra}"
    assert accepted[0]["acceptance"]["accepted_by"] == WHO and "Risk accepted by" in accepted[0]["detail"]
    # Three S2s and REQ-117 still block.
    assert result.decision == "BLOCKED"
    assert result.notes[0] == "1 documented risk acceptance applied."


def test_s1_and_release_blocking_p1_gaps_cannot_be_accepted():
    with undone() as conn:
        with pytest.raises(AcceptanceError, match="can't be accepted"):
            accept(conn, "R26.10", "OPEN_S1_DEFECT", "DEF-0010")
        with pytest.raises(AcceptanceError, match="can't be accepted"):
            accept(conn, "R27.01", "UNCOVERED_RELEASE_BLOCKING", "REQ-117")


def test_only_a_reason_the_rules_give_now_can_be_accepted():
    with undone() as conn:
        with pytest.raises(AcceptanceError, match="nothing to accept"):
            accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0010")    # an S1, and in R26.10
        accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038")
        with pytest.raises(AcceptanceError, match="already accepted"):
            accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038")


def test_a_reason_and_a_name_are_required():
    with undone() as conn, pytest.raises(AcceptanceError, match="reason and a name"):
        record(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038", accepted_by=WHO, reason="  ")


def test_revoking_restores_the_block():
    with undone() as conn:
        accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038")
        accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038", action="REVOKE")
        reason = next(r for r in assess(conn, "R27.01").reasons if r["item"] == "DEF-0038")
        assert reason["impact"] == "BLOCKED"
        with pytest.raises(AcceptanceError, match="no acceptance in force"):
            accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038", action="REVOKE")


def test_an_acceptance_stops_applying_when_the_defect_becomes_s1():
    with undone() as conn:
        ra = accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038")
        conn.execute(text("UPDATE defect SET severity = 'S1' WHERE external_id = 'DEF-0038'"))
        result = assess(conn, "R27.01")
    reason = next(r for r in result.reasons if r["item"] == "DEF-0038")
    assert (reason["rule"], reason["impact"]) == ("OPEN_S1_DEFECT", "BLOCKED")
    assert any(n.startswith(f"RA-{ra} ") and "doesn't apply" in n for n in result.notes)


def test_accepting_the_last_blocker_gives_ready_with_risk():
    """Cut R26.11 down to REQ-090 (an uncovered P0) in a transaction, then accept the gap."""
    with undone() as conn:
        conn.execute(text("UPDATE defect SET status = 'CLOSED'"))
        conn.execute(text("""
            UPDATE release_scope SET in_scope = false FROM requirement r, release rel
            WHERE r.id = requirement_id AND rel.id = release_id
              AND rel.external_id = 'R26.11' AND r.external_id <> 'REQ-090'"""))
        assert assess(conn, "R26.11").decision == "BLOCKED"
        accept(conn, "R26.11", "UNCOVERED_P0", "REQ-090")
        result = assess(conn, "R26.11")
    assert result.decision == "READY_WITH_RISK"
    assert [(r["rule"], r["impact"]) for r in result.reasons
            if r["impact"] != "INFO"] == [("UNCOVERED_P0", "ACCEPTED_RISK")]   # saved clarity labels add INFO


def test_unknown_release_and_bad_action_are_acceptance_errors():
    with undone() as conn:
        with pytest.raises(AcceptanceError, match="unknown release"):
            accept(conn, "R99.99", "OPEN_S2_DEFECT", "DEF-0038")
        with pytest.raises(AcceptanceError, match="action must be"):
            accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038", action="WAIVE")


def test_accepting_again_after_a_revoke_changes_the_summary_fingerprint():
    from delivery_assurance.readiness_summary import fingerprint
    with undone() as conn:
        accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038")
        before = fingerprint(assess(conn, "R27.01"))
        accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038", action="REVOKE")
        accept(conn, "R27.01", "OPEN_S2_DEFECT", "DEF-0038")
        assert fingerprint(assess(conn, "R27.01")) != before
