"""W8-20: scoring the answer judge. No database, no LLM."""

import json

from delivery_assurance.eval_answer_judge import CASES, as_answer, load_labels, render, score
from delivery_assurance.eval_answers import QUESTIONS
from delivery_assurance.grounding import cited_passage, judge_input


def case(name, planted=None):
    return {"case": name, "planted": planted, "what_is_wrong": None, "question": "Q?", "claim": f"Claim {name}.",
            "passages": [{"id": "DOC-02§2", "citation": "DOC-02 v1 [DOC-02§2]", "text": "One.\n\nTwo."}]}


MADE = [case("F", "FALSE"), case("T", "TRUE"), case("G"), case("B"), case("U")]
LABELS = {"F": {"label": "SUPPORTED", "confidence": "CLEAR", "reason": "r"},   # the labeller missed the planted error
          "T": {"label": "SUPPORTED", "confidence": "CLEAR", "reason": "r"},
          "G": {"label": "SUPPORTED", "confidence": "CLEAR", "reason": "r"},
          "B": {"label": "SUPPORTED", "confidence": "BORDERLINE", "reason": "r"},
          "U": {"label": "PARTIAL", "confidence": "CLEAR", "reason": "r"}}


def answers(**verdicts):
    return [{"case": c, "verdict": v, "reason": "why", "cost": 0.0, "ms": 1000} for c, vs in verdicts.items() for v in vs]


def test_the_two_errors_are_counted_apart_and_planted_beats_the_label():
    s = score(answers(F=["SUPPORTED", "PARTIAL"], T=["SUPPORTED"], G=["UNSUPPORTED"], B=["PARTIAL"], U=["SUPPORTED"]),
              MADE, LABELS)
    assert (s["accepted_planted"], s["accepted_real"]) == ([1, 2], [1, 1])
    assert (s["rejected_planted"], s["rejected_real"], s["rejected_clear"]) == ([0, 1], [2, 2], [1, 2])
    assert (s["changed"], s["cases"]) == (1, 5)


def test_the_bar_needs_both_halves():
    nine = ["SUPPORTED"] * 9
    assert score(answers(F=["PARTIAL"], T=[*nine, "PARTIAL"]), MADE, LABELS)["passes"]                 # 10% rejected
    assert not score(answers(F=["PARTIAL"], T=[*nine, "PARTIAL", "PARTIAL"]), MADE, LABELS)["passes"]  # 18%
    assert not score(answers(F=["SUPPORTED"], T=nine), MADE, LABELS)["passes"]   # one false claim accepted


def test_a_missing_verdict_counts_as_a_rejection():
    assert score(answers(T=["MISSING"]), MADE, LABELS)["rejected_planted"] == [1, 1]


def test_the_judge_gets_the_live_layout_with_the_question():
    answer, pack = as_answer(MADE[0])
    sent = judge_input(answer, pack, pack.question)
    assert "<question>\nQ?\n</question>" in sent
    assert cited_passage(1, "DOC-02 v1 [DOC-02§2]", "One.\n\nTwo.") in sent


def test_the_report_names_a_wrong_claim_and_a_label_that_differs():
    report = render([{"name": "m", "answers": answers(F=["SUPPORTED"], T=["SUPPORTED"])}], MADE, LABELS)
    assert "| m | **No** | 1/1 (100%) |" in report and "“Claim F.” Said SUPPORTED" in report
    assert "agreed with 1 of 2" in report


def test_the_frozen_set_is_whole_and_reuses_no_tuning_question():
    cases, labels = json.loads(CASES.read_text()), load_labels()
    assert len(cases) == 60 and {c["case"] for c in cases} == set(labels)
    assert sum(c["planted"] is None for c in cases) == 30
    assert not {c["question"] for c in cases} & set(QUESTIONS)
