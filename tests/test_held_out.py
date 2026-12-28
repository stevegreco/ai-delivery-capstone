"""The held-out check: the sample stays frozen, labels come before ratings, and the sums are right."""

import csv
import sys
from collections import Counter

import pytest

from delivery_assurance import eval_held_out as ho

CASES = [{"case": f"C{i}", "source_ac": "AC-1", "requirement": "Refunds", "criterion": f"Given {i}, then it is fast."}
         for i in range(3)]


def answers(*given):
    it = iter(given)
    return lambda _prompt: next(it)


def test_the_sample_is_15_criteria_and_none_was_used_for_tuning():
    cases = ho.read(ho.CASES)
    assert len({c["case"] for c in cases}) == 15
    assert max(Counter(c["source_ac"] for c in cases).values()) == 2
    with (ho.ROOT / "eval/labels/ac_labels.csv").open() as f:
        tuned_on = {r["acceptance_criterion_id"] for r in csv.DictReader(f)}
    assert not tuned_on & {c["case"] for c in cases}


def test_labelling_stops_and_resumes_and_repeats_a_bad_answer(tmp_path):
    path = tmp_path / "labels.csv"
    assert ho.label_all(CASES, path, answers("a?", "fast", "q")) == 2
    assert ho.label_all(CASES, path, answers("x", "T", "", "i", "no input")) == 0
    assert [(r["case"], r["label"], r["reason"], r["unsure"]) for r in ho.read(path)] == [
        ("C0", "AMBIGUOUS", "fast", "yes"), ("C1", "TESTABLE", "", ""), ("C2", "INCOMPLETE", "no input", "")]


def test_the_model_is_not_called_until_every_case_is_labelled(tmp_path, monkeypatch):
    monkeypatch.setattr(ho, "LABELS", tmp_path / "none.csv")
    monkeypatch.setattr(ho, "classify_ac", lambda *a: pytest.fail("called the model"))
    monkeypatch.setattr(sys, "argv", ["eval-held-out"])
    with pytest.raises(SystemExit):
        ho.main()


def test_the_labelling_screen_never_shows_a_rating(tmp_path, capsys):
    ho.label_all(CASES, tmp_path / "l.csv", answers("q"))
    shown = capsys.readouterr().out
    assert "Given 0" in shown and "AC-1" not in shown


def test_the_report_counts_every_run_and_lists_disagreements():
    labels = {c["case"]: {"label": l, "reason": "r", "unsure": ""}
              for c, l in zip(CASES, ["AMBIGUOUS", "TESTABLE", "INCOMPLETE"])}
    rated = {"C0": [("AMBIGUOUS", "w", .001)] * 3, "C1": [("AMBIGUOUS", "w", .001)] * 3,
             "C2": [("AMBIGUOUS", "w", .001)] * 2 + [("INCOMPLETE", "w", .001)]}
    out = ho.report(CASES, labels, rated, "m")
    assert "exact label | 4/9 (44%)" in out
    assert "testable or not | 6/9 (67%)" in out
    assert "**C1**" in out and "**C2**" in out and "**C0**" not in out
    assert "$0.0090" in out
