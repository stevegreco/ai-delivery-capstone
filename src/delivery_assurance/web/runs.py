"""Runs and cost: the model calls already logged in llm_call. Read only, and no model is called.

The quality comparison between models is W6-03's result, so it isn't here.
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import Connection, text

from delivery_assurance.llm.usage import ensure_table
from delivery_assurance.web.core import db, last_project, page

router = APIRouter()

RECENT = 25

# Prompt slug (before @vN) -> plain-English task name for non-technical readers.
PROMPT_TASKS = {
    "grounded-answer": "Answer a document question",
    "answer-judge": "Fact-check a document answer",
    "grounding-judge": "Fact-check drafted criteria (and answers, until Dec 29)",
    "ac-generation": "Draft acceptance criteria",
    "test-generation": "Draft test cases",
    "test-oracle-judge": "Fact-check a draft test",
    "ac-classifier": "Check AC clarity",
    "ac-label-decisions": "Check AC clarity (comparison)",
    "golden-test-match": "Match golden test scenario",
    "workflow-diagram": "Read workflow diagram",
    "test-execution-agent": "Run a test (mock agent)",
    "ungrounded-test": "Baseline test (ungrounded)",
    "ungrounded-test-cited": "Baseline test (cited)",
}

STOP_REASONS = {
    "end_turn": "Completed",
    "max_tokens": "Hit length limit",
    "stop_sequence": "Stopped",
    "tool_use": "Called a tool",
}


def task_name(prompt_version: str) -> str:
    slug = prompt_version.split("@", 1)[0]
    return PROMPT_TASKS.get(slug, prompt_version)


def stop_label(reason: str | None) -> str:
    if not reason:
        return "-"
    return STOP_REASONS.get(reason, reason)

# input_tokens leaves out what the cache read or wrote, so the three add up to the whole input.
TOTALS = """
    count(*) AS calls,
    sum(input_tokens + cache_read_tokens + cache_write_tokens) AS tokens_in,
    sum(cache_read_tokens) AS cached,
    sum(output_tokens) AS tokens_out,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS latency_ms,
    sum(cost_usd) AS cost_usd,
    count(*) FILTER (WHERE cost_usd IS NULL) AS unpriced
"""


@router.get("/runs", response_class=HTMLResponse)
def runs(request: Request, conn: Connection = Depends(db)):
    """What the logged calls cost in total, by prompt and model, and the latest ones."""
    ensure_table(conn)
    total = conn.execute(text(f"SELECT {TOTALS} FROM llm_call")).mappings().one()
    by_prompt = conn.execute(text(f"""
        SELECT prompt_version, model, {TOTALS} FROM llm_call
        GROUP BY prompt_version, model ORDER BY cost_usd DESC NULLS LAST, prompt_version, model
    """)).mappings().all()
    calls = conn.execute(text("""
        SELECT id, called_at AT TIME ZONE 'UTC' AS called_at, prompt_version, model,
               input_tokens + cache_read_tokens + cache_write_tokens AS tokens_in,
               cache_read_tokens AS cached, output_tokens AS tokens_out,
               latency_ms, cost_usd, stop_reason
        FROM llm_call ORDER BY id DESC LIMIT :n
    """), {"n": RECENT}).mappings().all()
    return page(request, "runs.html", conn, project=last_project(request, conn), total=total, by_prompt=by_prompt, calls=calls,
                task_name=task_name, stop_label=stop_label)
