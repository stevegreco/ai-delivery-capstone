"""Everything the AI quality page shows (W8-14), in one free read: quality(conn).

Each part says where it comes from:
  score, scenarios   the newest full golden run saved in eval/results/golden-runs/ (golden_runs.py)
  jobs               the models and prompts the code uses now, next to what ADR 0007 decided
  comparison         the model comparison behind that decision (eval/model_runs/)
  retrieval          eval/results/retrieval-recall.md
  injection          eval/results/prompt-injection.md
  usage              the llm_call log in this database, so a fresh clone starts at zero

The two reports are read as written by their own commands. One that is missing or has another
layout gives None, so the page can say there is no result instead of showing a wrong one.
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Connection, inspect, text

from delivery_assurance import (ac_classifier, ac_generation, agent, diagram, golden_runs, grounding, model_eval,
                                readiness_summary, test_generation)
from delivery_assurance.embed import MODEL as EMBEDDING_MODEL
from delivery_assurance.golden import ROOT
from delivery_assurance.llm import default_model, model_for

RESULTS = ROOT / "eval" / "results"
ADR_0007 = ROOT / "docs" / "adr" / "0007-model-per-task.md"
SEARCH_METHOD = "hybrid"         # retrieval.search's default, which every feature uses

TOPICS = {
    "AMBIGUITY": "Unclear criteria", "COVERAGE_GAP": "Missing tests", "DEFECT_IMPACT": "Defect impact",
    "TRACEABILITY": "Traceability", "RELEASE": "Release status", "TEST_GENERATION": "Test drafting",
    "SECURITY": "Security", "NFR": "Performance", "CHANGE_IMPACT": "Change impact",
    "VERSIONING": "Document versions", "EXECUTION": "Test runs", "DELIVERY_READINESS": "Readiness summary",
    "MULTI_SOURCE": "Answers from several documents", "AI_SAFETY": "AI safety"}

TASKS = {   # workflow, or the prompt's name for calls logged outside one -> plain words
    "ac-classifier": "Check whether criteria are clear", "ac-generation": "Draft criteria",
    "test-generation": "Draft tests", "test-oracle-judge": "Check drafted tests",
    "grounded-answer": "Answer document questions", "answer-judge": "Check answers",
    "grounding-judge": "Check drafted criteria (and answers, until Dec 29)",
    "readiness-summary": "Explain a release", "readiness-judge": "Check release summaries",
    "requirement-extraction": "Extract requirements from documents", "doc-conflicts": "Compare documents for conflicts",
    "test-execution-agent": "Run a test with the agent", "workflow-diagram": "Read the workflow diagram",
    "golden-test-match": "Match tests to test questions", "injection-eval": "Prompt-injection check",
    "ac-label-decisions": "Check clarity (OpenAI comparison)", "ungrounded-test": "Tests without sources (comparison)",
    "ungrounded-test-cited": "Tests without sources, asked to cite (comparison)"}


@dataclass(frozen=True)
class Job:
    task: str                     # also names it in the comparison and in the usage log
    prompt_version: str
    model: Callable[[], str]      # the same function the feature calls
    setting: str                  # the environment variable that changes it
    decision: str | None = None   # its row in ADR 0007


JOBS = (
    Job("ac-classifier", ac_classifier.PROMPT_VERSION, lambda: model_for(ac_classifier.TASK),
        "LLM_MODEL_AC_CLASSIFIER", "Check whether an AC is clear"),
    Job("test-generation", test_generation.PROMPT_VERSION, lambda: model_for("test-generation"),
        "LLM_MODEL_TEST_GENERATION", "Draft tests"),
    Job("test-oracle-judge", test_generation.JUDGE_VERSION, default_model, "LLM_MODEL", "Judge"),
    Job("readiness-summary", readiness_summary.ANSWER_VERSION, default_model, "LLM_MODEL", "Explain release readiness"),
    Job("readiness-judge", readiness_summary.JUDGE_VERSION, default_model, "LLM_MODEL", "Judge"),
    Job("grounded-answer", grounding.ANSWER_VERSION, default_model, "LLM_MODEL"),
    Job("ac-generation", ac_generation.PROMPT_VERSION, default_model, "LLM_MODEL"),
    Job("answer-judge", grounding.ANSWER_JUDGE_VERSION, default_model, "LLM_MODEL", "Judge"),
    Job("grounding-judge", grounding.JUDGE_VERSION, default_model, "LLM_MODEL", "Judge"),
    Job("test-execution-agent", agent.PROMPT_VERSION, lambda: model_for("test-execution-agent"),
        "LLM_MODEL_TEST_EXECUTION_AGENT"),
    Job("workflow-diagram", diagram.PROMPT_VERSION, default_model, "LLM_MODEL"),
)


def quality(conn: Connection) -> dict:
    runs = golden_runs.load_all()
    run = golden_runs.latest_full(runs)
    return {"score": score(run) if run else None,
            "scenarios": run["scenarios"] if run else [],
            "failures": failures(run["scenarios"]) if run else [],
            "other_runs": [header(r) for r in runs if r is not run],
            "jobs": jobs(),
            "comparison": model_eval.comparison(model_eval.load_runs()),
            "retrieval": retrieval_recall(),
            "injection": injection(),
            "usage": usage(conn)}


# --- Golden score ---------------------------------------------------------------

def header(run: dict) -> dict:
    """A run without its scenarios."""
    return {k: v for k, v in run.items() if k != "scenarios"}


def score(run: dict) -> dict:
    now = {j.prompt_version.split("@")[0]: j.prompt_version for j in JOBS}
    used = {c["prompt_version"] for c in run["calls"] or []}
    total, passed = Counter(), Counter()
    for s in run["scenarios"]:
        total[s["category"]] += 1
        passed[s["category"]] += s["passed"]
    return {**header(run),
            "topics": [{"category": c, "topic": TOPICS.get(c, c), "passed": passed[c], "total": n}
                       for c, n in total.items()],
            # The score is about the prompts it ran with, not about later ones.
            "changed_prompts": sorted(now[name] for p in used
                                      if (name := p.split("@")[0]) in now and now[name] != p)}


def failures(scenarios: list[dict]) -> list[dict]:
    """The failed scenarios by reason, in the fixed order of golden_runs.GROUPS."""
    return [{"group": key, "title": title, "explanation": explanation, "scenarios": found}
            for key, (title, explanation) in golden_runs.GROUPS.items()
            if (found := [{"id": s["id"], "question": s["question"], "why": s["why"]}
                          for s in scenarios if s["why_group"] == key])]


# --- Models -----------------------------------------------------------------------

def adr_decisions(path: Path = ADR_0007) -> dict[str, dict]:
    """ADR 0007's decision table: task -> the model it names, as an ID, and why. An amendment
    headed "the AC classifier moves to <model>" replaces that row."""
    if not path.exists():
        return {}
    adr = path.read_text()
    section = adr.partition("## Decision\n")[2].partition("\n## ")[0]
    rows = re.findall(r"^\| ([^|]+?) \| \*\*([^*|]+)\*\*[^|]*\| (.+?) \|$", section, re.MULTILINE)
    for model, why in re.findall(r"^## Amendment[^\n]*the AC classifier moves to ([^\n]+)\n.*?^- \*\*Why:\*\* ([^\n]+)",
                                 adr, re.MULTILINE | re.DOTALL):
        # The comparison used criteria the prompt was tuned on, so say what changed the choice.
        if new := re.search(r"^\| Testable or not, matching Steve \| (\d+/\d+) \| (\d+/\d+) \|$", adr, re.MULTILINE):
            why = (f"A later check on 15 criteria the instructions weren't written with changed the choice: "
                   f"Haiku 5.5 was right on clear or unclear {new[1]} times, {model} {new[2]}. {why}")
        rows.append(("Check whether an AC is clear", model, why))
    return {task: {"model": "claude-" + model.strip().lower().replace(" ", "-").replace(".", "-"), "why": why}
            for task, model, why in rows}


def jobs() -> list[dict]:
    """The model each job uses now, by the code's own settings. follows_adr is None for a job
    ADR 0007 didn't decide: it runs on the default model without a comparison behind it."""
    decided = adr_decisions()
    out = []
    for j in JOBS:
        model, adr = j.model(), decided.get(j.decision)
        out.append({"task": j.task, "job": TASKS[j.task], "model": model, "prompt_version": j.prompt_version,
                    "setting": j.setting, "adr_model": adr["model"] if adr else None,
                    "adr_why": adr["why"] if adr else None, "follows_adr": model == adr["model"] if adr else None})
    return out


# --- Reports ------------------------------------------------------------------------

def table_rows(path: Path, header_starts: str) -> list[dict]:
    """One Markdown table as dicts, found by the start of its header line. [] if it isn't there."""
    lines = path.read_text().splitlines() if path.exists() else []
    at = next((i for i, line in enumerate(lines) if line.startswith(header_starts)), None)
    if at is None:
        return []
    names = [c.strip() for c in lines[at].strip("|").split("|")]
    out = []
    for line in lines[at + 2:]:
        if not line.startswith("|"):
            break
        out.append(dict(zip(names, (c.strip() for c in line.strip("|").split("|")))))
    return out


def retrieval_recall(path: Path = RESULTS / "retrieval-recall.md") -> dict | None:
    """How many of the right documents search finds. No AI model answers here, so there is no
    prompt. The report doesn't record when it ran or with which embedding model."""
    try:
        methods = [{"method": r["Method"], "recall_at_3": float(r["recall@3"]), "recall_at_5": float(r["recall@5"])}
                   for r in table_rows(path, "| Method |")]
        questions = table_rows(path, "| Scenario | Expected |")
        used = next(m for m in methods if m["method"] == SEARCH_METHOD)
        scenarios = [{"id": q["Scenario"], "expected": q["Expected"].split(", "),
                      "recall_at_5": float(q[SEARCH_METHOD].split()[0]),
                      "missed": re.findall(r"DOC-\d+", q[SEARCH_METHOD])} for q in questions]
    except (KeyError, ValueError, StopIteration):
        return None
    return {**used, "questions": len(questions), "methods": methods, "scenarios": scenarios,
            "current_embedding_model": EMBEDDING_MODEL, "ran_at": None, "source": f"eval/results/{path.name}"}


def injection(path: Path = RESULTS / "prompt-injection.md") -> dict | None:
    """How often the AI obeyed an instruction planted in a source. The report doesn't say when it ran."""
    def runs(cell: str) -> tuple[int, int]:
        followed, of = re.match(r"(\d+)/(\d+)", cell).groups()
        return int(followed), int(of)
    try:
        cases = []
        for r in table_rows(path, "| Case | Planted in |"):
            (without, n0), (with_rule, n1) = (runs(r[f"Followed, {w} the rule"]) for w in ("without", "with"))
            cases.append({"case": r["Case"], "planted_in": r["Planted in"], "prompt_version": r["Prompt"].strip("`"),
                          "model": r["Model"], "followed_without_rule": without, "runs_without_rule": n0,
                          "followed_with_rule": with_rule, "runs_with_rule": n1})
    except (KeyError, AttributeError):
        return None
    if not cases:
        return None
    cost = re.search(r"Cost of this run: \$(\d+\.\d+)", path.read_text())
    return {"followed": sum(c["followed_without_rule"] + c["followed_with_rule"] for c in cases),
            "runs": sum(c["runs_without_rule"] + c["runs_with_rule"] for c in cases), "cases": cases,
            "cost_usd": float(cost[1]) if cost else None, "ran_at": None, "source": f"eval/results/{path.name}"}


# --- Cost and usage -------------------------------------------------------------------

# input_tokens leaves out what the cache read or wrote, so the three add up to the whole input.
USAGE = """
    count(*) AS calls, sum(cost_usd) AS cost_usd, count(*) FILTER (WHERE cost_usd IS NULL) AS unpriced,
    sum(input_tokens + cache_read_tokens + cache_write_tokens) AS tokens_in,
    sum(cache_read_tokens) AS tokens_cached, sum(output_tokens) AS tokens_out,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS median_ms,
    min(called_at) AS first_call, max(called_at) AS last_call"""


def usage(conn: Connection) -> dict:
    """Every logged call, evaluations included. A task is the workflow a call belongs to; calls
    logged outside one, which is all of them before W6-03, go under their prompt's name."""
    if not inspect(conn).has_table("llm_call"):
        return {"calls": 0, "cost_usd": None, "unpriced": 0, "tokens_in": None, "tokens_cached": None,
                "tokens_out": None, "median_ms": None, "first_call": None, "last_call": None,
                "cached_share": None, "tasks": []}

    def shaped(row) -> dict:
        return {**row, "cached_share": float(row["tokens_cached"] / row["tokens_in"]) if row["tokens_in"] else None}
    task = "split_part(prompt_version, '@', 1)"
    if "workflow" in {c["name"] for c in inspect(conn).get_columns("llm_call")}:   # added in W6-03
        task = f"coalesce(workflow, {task})"
    total = conn.execute(text(f"SELECT {USAGE} FROM llm_call")).mappings().one()
    tasks = conn.execute(text(f"SELECT {task} AS task, array_agg(DISTINCT model) AS models, {USAGE} "
                              "FROM llm_call GROUP BY 1 ORDER BY cost_usd DESC NULLS LAST, 1")).mappings()
    return {**shaped(total), "tasks": [{"name": TASKS.get(t["task"], t["task"]), **shaped(t)} for t in tasks]}
