"""How the app's own AI does, from an assistant. Text only, and no LLM calls."""

import pytest
from mcp.client import Client
from sqlalchemy import insert, text

from delivery_assurance import ai_quality, golden_runs, grounding
from delivery_assurance.llm.usage import LlmCall
from delivery_assurance.mcp_server import core, quality, server
from delivery_assurance.web.quality import model_name
from mcp_kit import APPS, rolled_back, words  # noqa: F401  (fixture)

MODELS = {"LLM_MODEL": "claude-haiku-5-5", "LLM_MODEL_AC_CLASSIFIER": "claude-sonnet-5-6",
          "LLM_MODEL_TEST_GENERATION": "claude-sonnet-5-6", "LLM_MODEL_TEST_EXECUTION_AGENT": ""}


async def ask(part: str | None = None):
    async with Client(server.build(), extensions=APPS) as client:
        return await client.call_tool("get_ai_quality", {} if part is None else {"part": part})


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    for name, model in MODELS.items():
        monkeypatch.setenv(name, model)


@pytest.fixture
def log(rolled_back):  # noqa: F811
    """An empty call log in front of the real one, for this connection only."""
    rolled_back.execute(text("CREATE TEMP TABLE llm_call (LIKE public.llm_call INCLUDING ALL) ON COMMIT DROP"))

    def add(workflow: str, cost: float | None, calls: int = 1, **more) -> None:
        row = {"provider": "test", "model": "claude-haiku-5-5", "prompt_version": f"{workflow}@v1", "prompt_hash": "h",
               "input_tokens": 100, "cache_read_tokens": 300, "cache_write_tokens": 0, "output_tokens": 50,
               "latency_ms": 2000, "cost_usd": cost, "workflow": workflow, **more}
        rolled_back.execute(insert(LlmCall), [row] * calls)
    return add


@pytest.mark.anyio
@pytest.mark.parametrize("part", [None, *quality.PARTS])
async def test_every_part_is_a_short_text_with_its_sources_and_calls_no_model(monkeypatch, part):
    def paid(*args, **kwargs):
        raise AssertionError("a model was called")
    monkeypatch.setattr(grounding, "complete", paid)
    got = await ask(part)
    assert not got.is_error and got.structured_content is None and core.DRAWN not in (got.meta or {})
    assert len(words(got)) < (3_000 if part is None else 5_000)
    source = {None: "eval/results/golden-runs/", "models": quality.ADR, "usage": quality.LOG,
              "golden": "eval/results/golden-runs/", "search": "eval/results/retrieval-recall.md"}[part]
    assert source in words(got) and words(got).endswith("/quality")


@pytest.mark.anyio
async def test_an_unknown_part_is_refused_and_says_which_exist():
    got = await ask("tokens")
    assert got.is_error and all(p in words(got) for p in quality.PARTS)
    assert not (await ask(" Usage ")).is_error


@pytest.mark.anyio
async def test_each_job_names_its_model_setting_and_reason():
    got = words(await ask("models"))
    for j in ai_quality.jobs():
        [line] = [x for x in got.splitlines() if x.startswith("- ") and j["job"] in x and "set by" in x]
        assert f"{model_name(j['model'])}, set by {j['setting']}." in line
        assert ("No comparison is behind this" in line) == (j["adr_why"] is None)
        assert j["adr_why"] is None or quality.bare(j["adr_why"]) in line
    assert "57 of 57 usable, 25 of 27 expected topics, $0.0077 each" in got


@pytest.mark.anyio
async def test_a_setting_that_departs_from_the_decision_says_so(monkeypatch):
    monkeypatch.setenv("LLM_MODEL_TEST_GENERATION", "claude-opus-5-6")
    assert "Draft tests: Opus 5.6, set by LLM_MODEL_TEST_GENERATION. This departs from ADR 0007, which chose Sonnet 5.6" \
        in words(await ask("models"))
    assert "Set differently from ADR 0007: Draft tests (it chose Sonnet 5.6)" in words(await ask())


@pytest.mark.anyio
async def test_usage_adds_up_and_an_unpriced_call_is_unknown_not_free(log):
    log("test-generation", 0.5, calls=2)
    log("grounded-answer", None, model="new-model")
    got = words(await ask("usage"))
    assert "3 calls, " in got and "Cost: $1.00 plus an unknown cost for 1 call with no known price." in got
    assert "1,200 input tokens, 75% of them read from cache, and 150 output tokens. Median wait 2.0 s." in got
    assert "- Draft tests: $1.00, 2 calls, 800 tokens in (75% cached), 100 out" in got
    assert "- Answer document questions: unknown (1 call with no known price), 1 call," in got
    assert "$0.00" not in got and quality.NOT_LOGGED in got
    assert "Highest cost: Draft tests $1.00; Answer document questions unknown" in words(await ask())


@pytest.mark.anyio
async def test_the_cheaper_tasks_are_counted_together(log):
    for n in range(quality.LISTED):
        log(f"task-{n}", 1.0)
    log("small-1", 0.25)
    log("small-2", None)
    got = words(await ask("usage"))
    assert "- and 2 more tasks: $0.25 plus an unknown cost for 1 call with no known price, 2 calls" in got
    assert "small-1" not in got


@pytest.mark.anyio
async def test_an_empty_log_is_no_result(log):
    for part in (None, "usage"):
        got = await ask(part)
        assert not got.is_error and "No AI call is logged" in words(got).replace("no AI", "No AI")
        assert "0 calls" not in words(got)


@pytest.mark.anyio
async def test_the_score_is_the_stored_run():
    run = golden_runs.latest_full(golden_runs.load_all())
    got = words(await ask("golden"))
    assert f"{run['passed']} of {run['total']} test questions passed" in got and run["commit"] in got
    assert all(s["id"] in got for s in run["scenarios"] if not s["passed"])
    for t in ai_quality.score(run)["topics"]:
        assert f"- {t['topic']}: {t['passed']} of {t['total']}" in got


@pytest.mark.anyio
async def test_search_compares_the_methods():
    got = words(await ask("search"))
    for m in ai_quality.retrieval_recall()["methods"]:
        [line] = [x for x in got.splitlines() if x.startswith(f"- {m['method']}")]
        assert f"{m['recall_at_3']:.0%}" in line and f"{m['recall_at_5']:.0%}" in line
    assert ai_quality.EMBEDDING_MODEL in got and "over 10 test questions" in got and "0 of 30 runs" in got


@pytest.mark.anyio
async def test_a_missing_report_is_no_result(monkeypatch):
    monkeypatch.setattr(golden_runs, "load_all", lambda: [])
    monkeypatch.setattr(ai_quality.model_eval, "load_runs", lambda: [])
    monkeypatch.setattr(ai_quality, "retrieval_recall", lambda: None)
    monkeypatch.setattr(ai_quality, "injection", lambda: None)
    assert words(await ask()).lower().count("no result") >= 3
    assert "no result" in words(await ask("golden")) and "no result is saved" in words(await ask("models"))
    assert words(await ask("search")).count("no result") == 2
