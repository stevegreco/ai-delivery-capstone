"""W8-14: golden runs as data, and the one read behind the AI quality page. No paid calls."""

import json
import re
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select, text

from delivery_assurance import ai_quality, eval_golden, golden_runs, model_eval
from delivery_assurance.db import get_engine
from delivery_assurance.golden import ROOT, Answer, load_scenarios
from delivery_assurance.golden_scorers import Options
from delivery_assurance.llm.usage import LlmCall, record

W8_02 = next(r for r in golden_runs.load_all() if r["label"] == "w8-02")
FINAL = (ROOT / "eval" / "results" / "final-evaluation.md").read_text()
BASELINE = json.loads((ROOT / "eval" / "baselines" / "golden-w8-02.json").read_text())


def by_id(run: dict) -> dict:
    return {s["id"]: s for s in run["scenarios"]}


# --- The imported final evaluation ---------------------------------------------------

def test_the_imported_score_matches_the_report():
    passed, failed = map(int, re.search(r"\*\*(\d+) pass, (\d+) fail\*\*", FINAL).groups())
    assert (W8_02["passed"], W8_02["failed"], W8_02["total"]) == (passed, failed, 30) == (23, 7, 30)
    assert W8_02["commit"] == "9d99aa6" and W8_02["model"] == "claude-haiku-5-5"
    assert f"{W8_02['cost_usd']:.2f}" == "0.15"
    assert sum(c["cost_usd"] for c in W8_02["calls"]) == pytest.approx(W8_02["cost_usd"], abs=1e-4)


def test_every_imported_scenario_matches_the_baseline():
    stored = by_id(W8_02)
    for row in BASELINE["scenarios"]:
        s = stored[row["scenario"]]
        assert (s["status"], s["got"], s["expected"], s["evidence"], s["cost_usd"], s["document_recall"]) == (
            row["status"], row["got"], row["expected"], row["detail"], row["cost_usd"], row["doc_recall"])


def test_every_failed_scenario_has_a_reason_in_the_right_group():
    failed = {s["id"]: s for s in W8_02["scenarios"] if not s["passed"]}
    assert all(s["why"] for s in failed.values())
    assert all(s["why"] is None for s in W8_02["scenarios"] if s["passed"])
    assert {k: s["why_group"] for k, s in failed.items()} == {
        **{f"G-02{n}": "DIFFERENT_RULE" for n in range(2, 7)}, "G-027": "MISSED_DOCUMENT", "G-029": "MISSED_POINT"}
    assert failed["G-027"]["missing_documents"] == ["DOC-05"] and "didn't find DOC-05" in failed["G-027"]["why"]
    assert "similarity is not enough" in failed["G-029"]["why"]


def test_what_the_old_run_did_not_keep_stays_empty():
    s = by_id(W8_02)
    assert s["G-004"]["found_documents"] is None and s["G-004"]["missing_documents"] == []   # recall 1.0
    assert s["G-001"]["missing_documents"] is None                                           # never scored
    assert "didn't keep" in W8_02["source"]


# --- Reasons ---------------------------------------------------------------------------

def failed_row(**changes) -> dict:
    return {"scenario": "G-011", "category": "COVERAGE_GAP", "status": "FAIL", "expected": "GAP_IDENTIFIED",
            "got": "COVERED", "detail": "d", **changes}


def test_any_failure_gets_a_reason_even_an_unknown_kind():
    why = golden_runs.explain_failure
    assert why(failed_row()) == ("WRONG_RESULT", "Expected GAP_IDENTIFIED, got COVERED. d")
    assert "other requirements" in why(failed_row(got="GAP_IDENTIFIED", requirements=["REQ-1"]))[1]
    assert why(failed_row(status="ERROR", got=None, detail="KeyError: x"))[0] == "ERROR"
    assert why(failed_row(category="DEFECT_IMPACT", got="INFO", detail=""))[0] == "DIFFERENT_RULE"
    # A defect scenario that fails for another reason isn't excused by the known disagreement.
    assert why(failed_row(category="DEFECT_IMPACT", got="BLOCKED"))[0] == "WRONG_RESULT"


# --- Storing a run ----------------------------------------------------------------------

def fake_run(state=lambda s: s.expected_state, **meta) -> dict:
    rows = [eval_golden.score(s, Answer(state(s), requirements=s.expected_requirements,
                                        documents=s.expected_documents, detail="x")) for s in load_scenarios()]
    return golden_runs.build(rows, {"commit": "abc", "model": "m", **meta}, started_at=None,
                             finished_at=datetime(2030, 1, 1, tzinfo=timezone.utc), calls=[], label="fake")


def test_a_stored_run_reads_back_the_same(tmp_path):
    run = fake_run()
    golden_runs.save(run, tmp_path)
    assert golden_runs.load_all(tmp_path) == [run]
    assert run["passed"] == 30 and by_id(run)["G-011"]["found_requirements"] == ["REQ-013"]


def test_a_run_that_left_scenarios_out_does_not_replace_the_score():
    free = fake_run(lambda s: "SKIPPED" if s.category == "AMBIGUITY" else s.expected_state)
    assert free["not_scored"] == 6
    assert golden_runs.latest_full([free, W8_02]) is W8_02
    assert golden_runs.latest_full([free]) is None


def test_golden_eval_saves_its_run(tmp_path, monkeypatch, capsys):
    """The whole command with a fake scorer that logs one call."""
    def scorer(conn, s, opts: Options) -> Answer:
        if s.id == "G-001":
            with get_engine().begin() as c:
                record(c, provider="test", model="fake-model", prompt_version="fake@v1", prompt_hash="h", input_tokens=1,
                       output_tokens=1, cache_read_tokens=0, cache_write_tokens=0, latency_ms=1, cost_usd=0.5,
                       request_id="req_test_golden_run")
        return Answer(s.expected_state, requirements=s.expected_requirements, cost_usd=0.5 if s.id == "G-001" else 0)
    monkeypatch.setattr(eval_golden, "scorer_for", lambda s: scorer)
    monkeypatch.setattr(eval_golden, "OUT_MD", tmp_path / "scorecard.md")
    monkeypatch.setattr(golden_runs, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(golden_runs, "ROOT", tmp_path)
    monkeypatch.setattr(eval_golden, "ROOT", tmp_path)
    monkeypatch.setattr(golden_runs, "git_commit", lambda: "abc1234")
    monkeypatch.setattr(sys, "argv", ["golden-eval"])
    try:
        eval_golden.main()
    finally:
        with get_engine().begin() as c:
            c.execute(delete(LlmCall).where(LlmCall.request_id == "req_test_golden_run"))
    [run] = golden_runs.load_all()
    assert run["passed"] == 30 and run["commit"] == "abc1234" and run["cost_usd"] == 0.5
    assert run["calls"] == [{"prompt_version": "fake@v1", "model": "fake-model", "calls": 1, "cost_usd": 0.5,
                             "unpriced": 0}]


# --- The page's one read -----------------------------------------------------------------

def test_quality_returns_every_part():
    with get_engine().connect() as conn:
        q = ai_quality.quality(conn)
        logged = conn.execute(select(text("count(*), sum(cost_usd)")).select_from(LlmCall)).one()
    s = q["score"]
    assert s["model"] and s["commit"] and s["calls"] and s["finished_at"]
    assert sum(t["passed"] for t in s["topics"]) == s["passed"]
    assert all(t["topic"] != t["category"] for t in s["topics"])
    assert sum(len(f["scenarios"]) for f in q["failures"]) == s["failed"]
    assert (q["usage"]["calls"], q["usage"]["cost_usd"]) == tuple(logged)
    assert sum(t["calls"] for t in q["usage"]["tasks"]) == logged[0]


def test_a_score_says_when_a_prompt_has_changed_since():
    run = {**W8_02, "calls": [{"prompt_version": "ac-classifier@v1"}, {"prompt_version": "golden-test-match@v1"}]}
    assert ai_quality.score(run)["changed_prompts"] == [ai_quality.ac_classifier.PROMPT_VERSION]


def test_jobs_use_the_live_settings_next_to_the_adr(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("LLM_MODEL_TEST_GENERATION", "claude-sonnet-5-6")
    monkeypatch.setenv("LLM_MODEL_AC_CLASSIFIER", "claude-sonnet-5-6")   # ADR 0007, amended Dec 28
    jobs = {j["task"]: j for j in ai_quality.jobs()}
    assert jobs["test-generation"]["adr_model"] == "claude-sonnet-5-6" and jobs["test-generation"]["follows_adr"]
    assert all(j["follows_adr"] in (True, None) for j in jobs.values())
    assert jobs["grounded-answer"]["follows_adr"] is None        # never compared
    clarity = jobs["ac-classifier"]                              # the amendment, not the first table
    assert clarity["model"] == clarity["adr_model"] == "claude-sonnet-5-6"
    assert "29/45" in clarity["adr_why"] and "39/45" in clarity["adr_why"]
    monkeypatch.setenv("LLM_MODEL_TEST_GENERATION", "claude-opus-5-6")
    [drafting] = [j for j in ai_quality.jobs() if j["task"] == "test-generation"]
    assert drafting["model"] == "claude-opus-5-6" and drafting["follows_adr"] is False


def test_the_comparison_matches_its_report():
    rows = {(r["task"], r["model"], r["effort"]): r for r in model_eval.comparison(model_eval.load_runs())}
    haiku, sonnet = rows["ac-classifier", "claude-haiku-5-5", "medium"], rows["test-generation", "claude-sonnet-5-6", "medium"]
    assert (haiku["good"], haiku["total"], haiku["clear_flagged"]) == (41, 45, 2)
    assert f"{haiku['cost_per_useful_usd']:.5f}" == "0.00035"
    assert (sonnet["good"], sonnet["total"], sonnet["golden_covered"], sonnet["golden_items"]) == (57, 57, 25, 27)
    assert f"{sonnet['cost_per_useful_usd']:.5f}" == "0.00767" and sonnet["prompt_versions"] == ["test-generation@v2"]


def test_the_retrieval_and_injection_reports_are_read_as_written():
    r = ai_quality.retrieval_recall()
    assert (r["method"], r["recall_at_3"], r["recall_at_5"], r["questions"]) == ("hybrid", 0.78, 0.95, 10)
    assert [s["missed"] for s in r["scenarios"] if s["id"] == "G-027"] == [["DOC-02", "DOC-05"]]
    i = ai_quality.injection()
    assert (i["followed"], i["runs"], i["cost_usd"]) == (0, 30, 0.3967)
    assert i["cases"][2]["prompt_version"] == "test-generation@v3" and i["cases"][2]["model"] == "claude-sonnet-5-6"


def test_a_missing_or_changed_report_gives_no_result(tmp_path):
    other = tmp_path / "other.md"
    other.write_text("| Case | Planted in |\n|---|---|\n| a | b |\n")
    assert ai_quality.injection(other) is None and ai_quality.injection(tmp_path / "none.md") is None
    assert ai_quality.retrieval_recall(other) is None and ai_quality.adr_decisions(tmp_path / "none.md") == {}


def test_usage_without_a_call_log_is_zero(monkeypatch):
    monkeypatch.setattr(ai_quality, "inspect", lambda conn: SimpleNamespace(has_table=lambda name: False))
    assert ai_quality.usage(None)["calls"] == 0
