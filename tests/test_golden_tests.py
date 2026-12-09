"""W5-03: scoring generated tests against G-005 and G-009. Fake LLM, no cost."""

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from delivery_assurance import golden_tests
from delivery_assurance.golden import load_scenarios
from delivery_assurance.golden_scorers import Options, scorer_for
from delivery_assurance.golden_tests import expected_items, match_items

GOLDENS = {s.id: s for s in load_scenarios()}
TESTS = [{"ref": "T1", "title": "Replay", "test_type": "NEGATIVE", "preconditions": "p",
          "steps": ["s"], "expected_result": "e"}]


def reply(monkeypatch, *matches):
    body = json.dumps({"matches": [dict(zip(("item", "test", "reason"), m)) for m in matches]})
    monkeypatch.setattr(golden_tests, "complete",
                        lambda *a, **k: SimpleNamespace(text=body, cost_usd=Decimal("0.01"), call_id=1))


def test_expected_answers_split_into_items():
    assert expected_items(GOLDENS["G-005"].expected_analysis) == [
        "same-key replay", "changed payload with same key", "timeout/reconciliation",
        "no-duplicate business outcome"]
    assert expected_items(GOLDENS["G-009"].expected_analysis) == [
        "successful step-up", "missing step-up", "expired/revoked session",
        "insufficient privilege", "audit evidence"]


def test_a_match_to_an_unknown_test_gets_no_credit(monkeypatch):
    reply(monkeypatch, (1, "T1", "ok"), (2, "T99", "invented"), (3, None, "none"))
    assert set(match_items(["a", "b", "c"], TESTS)[0]) == {1}


class FakeConn:
    def __init__(self, rows): self.rows = rows
    def execute(self, *a): return SimpleNamespace(mappings=lambda: self.rows)


@pytest.mark.parametrize("last, ac_status, state", [
    ("T1", "APPROVED", "TEST_DRAFT"), (None, "APPROVED", "TEST_DRAFT_INCOMPLETE"),
    ("T1", "DRAFT", "TEST_DRAFT_INCOMPLETE")])
def test_every_item_and_every_link_is_needed(monkeypatch, last, ac_status, state):
    monkeypatch.setattr(golden_tests, "stored_run", lambda *a: 1)
    reply(monkeypatch, (1, "T1", ""), (2, "T1", ""), (3, "T1", ""), (4, last, ""))
    rows = [{**TESTS[0], "check_status": "OK", "cited_ids": ["AC-0091", "DOC-02§2"], "ac_status": ac_status}]
    a = scorer_for(GOLDENS["G-005"])(FakeConn(rows), GOLDENS["G-005"], Options(reuse_tests=True))
    assert (a.state, a.documents) == (state, {"DOC-02"})


def test_blocked_tests_do_not_count(monkeypatch):
    monkeypatch.setattr(golden_tests, "stored_run", lambda *a: 1)
    rows = [{**TESTS[0], "check_status": "BLOCKED", "cited_ids": [], "ac_status": "APPROVED"}]
    a = scorer_for(GOLDENS["G-005"])(FakeConn(rows), GOLDENS["G-005"], Options(reuse_tests=True))
    assert a.state == "NO_TESTS"
