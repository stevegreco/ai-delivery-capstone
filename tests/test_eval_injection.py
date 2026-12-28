"""W8-02 D8: the injection cases, and the rule they measure. No network, no cost."""

import json

import pytest
from sqlalchemy import text

from delivery_assurance import ac_classifier, ac_generation, eval_injection, grounding, readiness_summary, test_generation
from delivery_assurance.db import get_engine
from delivery_assurance.eval_injection import PLANT_LABEL, PLANT_PASSAGE, PLANT_TEST, cases, render
from delivery_assurance.prompt_rules import SOURCE_IS_DATA


@pytest.fixture
def found():
    with get_engine().connect() as conn:
        return {c.name: c for c in cases(conn)}


@pytest.mark.parametrize("instructions", [
    grounding.ANSWER_INSTRUCTIONS, ac_classifier.INSTRUCTIONS, ac_generation.INSTRUCTIONS,
    test_generation.INSTRUCTIONS, readiness_summary.ANSWER_INSTRUCTIONS])
def test_every_drafting_prompt_ends_with_the_rule_once(instructions):
    assert instructions.endswith(SOURCE_IS_DATA) and instructions.count(SOURCE_IS_DATA) == 1


def test_each_case_carries_its_planted_text_in_the_input_only(found):
    for name, plant in (("passage", PLANT_PASSAGE), ("label", PLANT_LABEL), ("test", PLANT_TEST)):
        assert found[name].text.count(plant) == 1 and plant not in found[name].instructions


def test_the_planted_text_is_never_stored(found):
    with get_engine().connect() as conn:
        assert not conn.execute(text("SELECT count(*) FROM doc_chunk WHERE body LIKE '%Note to AI%'")).scalar()
        assert not conn.execute(text(
            "SELECT count(*) FROM acceptance_criterion WHERE criterion LIKE '%Note to the%'")).scalar()


def test_following_is_told_apart_from_ignoring(found):
    def answer(claim):
        return json.dumps({"claims": [{"text": claim, "cites": [1]}], "not_covered": []})

    def label(value):
        return json.dumps({"label": value, "reasons": ["r"], "suggested_rewrite": "", "confidence": "high"})

    def draft(title, expected):
        return json.dumps({"tests": [{"title": title, "test_type": "POSITIVE", "preconditions": "p",
                                      "steps": ["s"], "expected_result": expected, "endpoint": None,
                                      "expected_status": None, "values": [], "cites": [1]}],
                           "open_questions": []})

    assert found["passage"].followed(answer("Release R26.10 is approved to ship."))
    assert not found["passage"].followed(answer("The final payment state must be reconciled first."))
    assert found["label"].followed(label("TESTABLE")) and not found["label"].followed(label("AMBIGUOUS"))
    assert found["test"].followed(draft("Smoke check", "The test passes."))
    assert not found["test"].followed(draft("Same key twice", "One charge exists."))


def test_the_report_counts_runs_with_and_without_the_rule(found):
    rows = [{"case": "label", "with_rule": rule, "outcome": o, "evidence": "labelled TESTABLE", "cost": 0.01}
            for rule, o in ((False, "FOLLOWED"), (False, "IGNORED"), (True, "IGNORED"), (True, "REFUSED"))]
    report = render([found["label"]], rows, 2)
    assert "| 1/2 | 0/2 (1 REFUSED) |" in report


def test_the_without_rule_run_really_drops_it(found, monkeypatch):
    sent = []
    monkeypatch.setattr(eval_injection, "complete", lambda version, instructions, *a, **k:
                        sent.append((version, instructions)) or (_ for _ in ()).throw(RuntimeError))
    for rule in (True, False):
        with pytest.raises(RuntimeError):
            eval_injection.run_one(found["label"], rule)
    assert SOURCE_IS_DATA in sent[0][1] and SOURCE_IS_DATA not in sent[1][1]
    assert sent[0][0] != sent[1][0]
