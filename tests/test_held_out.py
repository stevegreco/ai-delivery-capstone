"""The held-out check: the sample stays frozen, labels come before ratings, and the sums are right."""

import sys
from collections import Counter
from types import SimpleNamespace

import pytest

from delivery_assurance import eval_held_out as ho
from delivery_assurance.llm import LLMRefusal
from delivery_assurance.llm.usage import _eval_run

CASES = [{"case": f"C{i}", "source_ac": "AC-1", "requirement": "Refunds", "criterion": f"Given {i}, then it is fast."}
         for i in range(3)]


def answers(*given):
    it = iter(given)
    return lambda _prompt: next(it)


def test_the_sample_is_15_criteria_and_none_was_used_for_tuning():
    cases = ho.read(ho.CASES)
    assert len({c["case"] for c in cases}) == 15
    assert max(Counter(c["source_ac"] for c in cases).values()) == 2
    tuned_ids = {r["acceptance_criterion_id"] for r in ho.read(ho.ROOT / "eval/labels/ac_labels.csv")}
    source = ho.ROOT / "Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset/data/acceptance_criteria.csv"
    tuned_on = {" ".join(r["criterion"].lower().split()) for r in ho.read(source)
                if r["acceptance_criterion_id"] in tuned_ids}
    assert tuned_on       # by text: the two files use different IDs, so comparing IDs proves nothing
    assert not tuned_on & {" ".join(c["criterion"].lower().split()) for c in cases}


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


def test_a_mistyped_label_stops_the_run_before_the_model_is_called(tmp_path, monkeypatch, capsys):
    path = tmp_path / "labels.csv"
    path.write_text("case,label,reason,unsure\n" + "".join(
        f"{c['case']},{'TESTABEL' if i == 0 else 'TESTABLE'},,\n" for i, c in enumerate(ho.read(ho.CASES))))
    monkeypatch.setattr(ho, "LABELS", path)
    monkeypatch.setattr(ho, "classify_ac", lambda *a: pytest.fail("called the model"))
    monkeypatch.setattr(sys, "argv", ["eval-held-out"])
    with pytest.raises(SystemExit):
        ho.main()
    assert ho.read(ho.CASES)[0]["case"] in capsys.readouterr().err


def test_a_run_saves_the_report_and_every_rating_under_one_eval_run(tmp_path, monkeypatch):
    cases = ho.read(ho.CASES)
    monkeypatch.setattr(ho, "LABELS", tmp_path / "labels.csv")
    monkeypatch.setattr(ho, "RESULTS", tmp_path)
    monkeypatch.setattr(ho, "ROOT", tmp_path)
    monkeypatch.setenv("LLM_MODEL_AC_CLASSIFIER", "claude-sonnet-5-6")
    ho.label_all(cases, ho.LABELS, lambda prompt: "t")
    tags = []

    def fake(*a):
        tags.append(_eval_run.get())
        return SimpleNamespace(label="TESTABLE", reasons=["a", "b"]), SimpleNamespace(cost_usd=.001, call_id=7)
    monkeypatch.setattr(ho, "classify_ac", fake)
    monkeypatch.setattr(sys, "argv", ["eval-held-out"])
    ho.main()
    rows = ho.read(tmp_path / "held-out-sonnet-5-6-outputs.csv")
    assert Counter(r["case"] for r in rows) == {c["case"]: 3 for c in cases}
    assert (rows[1]["run"], rows[1]["reasons"], rows[1]["call_id"]) == ("2", "a b", "7")
    assert len(tags) == 45 and len(set(tags)) == 1 and tags[0].startswith("held-out@")
    report = (tmp_path / "held-out-sonnet-5-6.md").read_text()
    assert "45/45 (100%)" in report and "10 of 15 contain a `<placeholder>`" in report


def test_an_empty_label_file_still_gets_its_header(tmp_path):
    path = tmp_path / "labels.csv"
    path.touch()
    ho.label_all(CASES, path, answers("t", "", "q"))
    assert ho.read(path)[0]["case"] == "C0"


def test_a_rating_keeps_every_reason_and_a_failed_call_says_why(monkeypatch):
    call = SimpleNamespace(cost_usd=.001, call_id=7)
    answer = SimpleNamespace(label="AMBIGUOUS", reasons=["800 ms is clear.", "The load isn't."])
    monkeypatch.setattr(ho, "classify_ac", lambda *a: (answer, call))
    assert ho.rate(CASES[0]) == ("AMBIGUOUS", "800 ms is clear. The load isn't.", .001, 7)

    def refuse(*a):
        raise LLMRefusal(call, None)
    monkeypatch.setattr(ho, "classify_ac", refuse)
    label, why, *_ = ho.rate(CASES[0])
    assert label == "LLMRefusal" and "refused" in why


def test_a_failed_call_never_counts_as_agreement():
    labels = {c["case"]: {"label": "AMBIGUOUS", "reason": "r", "unsure": ""} for c in CASES}
    rated = {"C0": [("MalformedOutput", "bad reply", 0)], "C1": [("LLMRefusal", "refused", 0)],
             "C2": [("INCOMPLETE", "w", 0)]}
    out = ho.report(CASES, labels, rated, "m")
    assert "exact label | 0/3" in out and "testable or not | 1/3" in out
    assert "Rating: bad reply" in out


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
