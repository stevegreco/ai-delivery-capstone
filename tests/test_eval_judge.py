"""W6-03: scoring a judge against the labels. No database, no LLM."""

from delivery_assurance.eval_judge import CURRENT, PROMPTS, batch_input, score
from delivery_assurance.grounding import cited_passage
from delivery_assurance.test_generation import JUDGE_INSTRUCTIONS, JUDGE_VERSION

CASES = [{"case": "J1", "planted": "INVENTS"}, {"case": "J2", "planted": None},
         {"case": "J3", "planted": None}, {"case": "J4", "planted": None}]
LABELS = {"J1": {"label": "SUPPORTED", "confidence": "CLEAR"},       # the labeler missed the planted error
          "J2": {"label": "PARTIAL", "confidence": "CLEAR"},
          "J3": {"label": "SUPPORTED", "confidence": "CLEAR"},
          "J4": {"label": "SUPPORTED", "confidence": "BORDERLINE"}}


def answers(**verdicts):
    return [{"case": c, "verdict": v} for c, vs in verdicts.items() for v in vs]


def test_the_two_errors_are_counted_apart_and_planted_beats_the_label():
    s = score(answers(J1=["SUPPORTED", "PARTIAL"], J2=["SUPPORTED"], J3=["SUPPORTED"], J4=["UNSUPPORTED"]),
              CASES, LABELS)
    assert s["missed_planted"] == [1, 2] and s["missed_real"] == [1, 1]
    assert s["false_alarm"] == [1, 2] and s["false_alarm_clear"] == [0, 1]
    assert (s["changed"], s["cases"]) == (1, 4)


def test_a_missing_verdict_counts_as_flagged():
    assert score(answers(J3=["MISSING"]), CASES, LABELS)["false_alarm"] == [1, 1]


def test_the_live_prompt_is_named_by_its_own_version():
    assert PROMPTS[CURRENT] == (JUDGE_VERSION, JUDGE_INSTRUCTIONS)
    assert JUDGE_VERSION.endswith(f"@{CURRENT}") and PROMPTS["v1"][0].endswith("@v1")


def test_the_eval_sends_passages_in_the_live_layout_and_keeps_v1s():
    cases = [{"claim": "C", "passages": [{"id": "DOC-02§2", "text": "One.\n\nTwo."}]}]
    assert cited_passage(1, "DOC-02§2", "One.\n\nTwo.") in batch_input(cases)
    assert "  [1] DOC-02§2: One.\n\nTwo." in batch_input(cases, "v1")
