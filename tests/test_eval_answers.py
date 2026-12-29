"""W8-19: the before/after answer report. No database, no LLM."""

import pytest

from delivery_assurance.eval_answers import QUESTIONS, render


def row(verdicts, blocked=False):
    return {"q": QUESTIONS[0], "claims": ["First."], "not_covered": [], "verdicts": verdicts,
            "reasons": ["Why."] * len(verdicts), "blocked": blocked, "cost": 0.001}


@pytest.mark.parametrize("made, line", [
    (row([], blocked=True), "- after: First. *[BLOCKED]*"),
    (row(["PARTIAL"]), "- after: First. *[PARTIAL]*"),
    (row(["SUPPORTED"]), "- after: First.")])
def test_a_first_sentence_shows_what_became_of_it(made, line):
    report = render([{**row(["SUPPORTED"]), "prompt": "before"}, {**made, "prompt": "after"}], "m", 1)
    assert line in report.splitlines()
