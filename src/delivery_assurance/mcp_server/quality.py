"""How good the app's own AI is, which model does each job, and what it has cost.

A free read of ai_quality.quality(), the same numbers as the web app's AI quality page. No model is
called. The reply is text only: there is no view for it."""

from delivery_assurance.ai_quality import quality
from delivery_assurance.mcp_server import core
from delivery_assurance.mcp_server.core import Refused, app_url, reply, text_tool
from delivery_assurance.web.quality import by_who, compared, day, model_name
from delivery_assurance.web.reasons import count

LISTED = 8      # tasks by cost in the text; the web app has them all
FEW = 3         # the same, in the summary
ADR = "docs/adr/0007-model-per-task.md"
LOG = "llm_call table"
NOT_LOGGED = ("Not in the log: what the person's own assistant does through this server, such as this chat or drafts it "
              "writes. That cost is unknown, not zero (ADR 0014).")


def text_tools(server) -> None:
    @text_tool(server, "AI quality, models and cost")
    def get_ai_quality(part: str = ""):
        """How the app's own AI features perform and what they cost: which model does each AI job and why,
        tokens, cache use, cost and wait time from the call log, the score on the test questions, and how well
        document search and the prompt-injection check did. Answers "which model drafts tests, and why?",
        "what has the AI cost?" and "how good is the search?". Covers the whole app, not one project or release.
        part: empty for a summary of everything, or one in detail: models, usage, golden or search."""
        if (wanted := part.strip().lower()) and wanted not in PARTS:
            raise Refused(f"There is no part {part.strip()}. The parts are {', '.join(PARTS)}, or leave it empty for a "
                          "summary of all of them.")
        with core.reading() as conn:
            q = quality(conn)
        return reply("\n".join(PARTS[wanted](q) if wanted else summary(q)), link=app_url("/quality"))


# --- In words -----------------------------------------------------------------------------

def usd(n) -> str:
    return "unknown" if n is None else f"${n:.2f}" if n >= 0.1 or not n else f"${n:.4f}"


def pct(share: float | None) -> str:
    return "unknown" if share is None else f"{100 * share:.0f}%"


def secs(ms: float | None) -> str:
    return "unknown" if ms is None else f"{ms / 1000:.1f} s"


def calls(n: int) -> str:
    return f"{n:,} {'call' if n == 1 else 'calls'}"


def cost(row: dict) -> str:
    """A cost, and how many calls it leaves out. A call without a known price is never counted as free."""
    if not row["unpriced"]:
        return usd(row["cost_usd"])
    left_out = f"{count(row['unpriced'], 'call')} with no known price"
    return f"unknown ({left_out})" if row["cost_usd"] is None else f"{usd(row['cost_usd'])} plus an unknown cost for {left_out}"


def bare(markdown: str) -> str:
    return markdown.replace("**", "").replace("`", "").rstrip(".")


# --- Models -------------------------------------------------------------------------------

def by_choice(jobs: list[dict]) -> list[list[dict]]:
    """Jobs with the same model, setting and reason, together."""
    groups: dict[tuple, list[dict]] = {}
    for j in jobs:
        groups.setdefault((j["model"], j["setting"], j["adr_model"], j["adr_why"]), []).append(j)
    return list(groups.values())


def why(j: dict) -> str:
    if j["follows_adr"] is None:
        return "No comparison is behind this: it runs on the default model."
    if not j["follows_adr"]:
        return f"This departs from ADR 0007, which chose {model_name(j['adr_model'])}: {bare(j['adr_why'])}."
    return f"Why (ADR 0007): {bare(j['adr_why'])}."


def models_part(q: dict) -> list[str]:
    lines = [f"The model each AI job uses now, by this server's settings. Decisions: {ADR}. Rule: the cheapest model "
             "that did the job well enough.", ""]
    for group in by_choice(q["jobs"]):
        lines.append(f"- {'; '.join(j['job'] for j in group)}: {model_name(group[0]['model'])}, set by "
                     f"{group[0]['setting']}. {why(group[0])}")
    lines.append("ADR 0007 tested the checking job on drafted tests only (eval/results/judge-comparison.md). Checking "
                 "answers has a test of its own (eval/results/answer-judge.md).")
    table = compared(q["comparison"], q["jobs"])
    if not table["rows"]:
        return [*lines, "", "Model comparison: no result is saved in eval/model_runs/."]
    lines += ["", f"The comparison behind it ({' and '.join(table['days'])}, medium effort, eval/model_runs/):"]
    for r in table["rows"]:
        lines.append(f"- {r['job']['job']}: " + "; ".join(compared_cell(r["cells"][m]) for m in table["models"]
                                                         if m in r["cells"]))
    return [*lines, f"It used {', '.join(table['prompts'])}, small samples and repeated runs. The app may use newer "
            "prompts now. The clarity prompt was written with the same 15 criteria this comparison used."]


def compared_cell(c: dict) -> str:
    topics = f", {c['golden_covered']} of {c['golden_items']} expected topics" if c.get("golden_items") else ""
    each = "cost unknown" if c["cost_per_useful_usd"] is None else f"${c['cost_per_useful_usd']:.4f} each"
    return (f"{model_name(c['model'])} {c['good']} of {c['total']} "
            f"{'right' if c['task'] == 'ac-classifier' else 'usable'}{topics}, {each}")


# --- Usage --------------------------------------------------------------------------------

def task_line(t: dict) -> str:
    return (f"- {t['name']}: {cost(t)}, {calls(t['calls'])}, {t['tokens_in']:,} tokens in "
            f"({pct(t['cached_share'])} cached), {t['tokens_out']:,} out, median {secs(t['median_ms'])}, "
            f"{', '.join(model_name(m) for m in t['models'])}")


def totals(u: dict) -> str:
    return (f"{calls(u['calls'])}, {day(u['first_call'])} to {day(u['last_call'])}. Cost: {cost(u)}. "
            f"{u['tokens_in']:,} input tokens, {pct(u['cached_share'])} of them read from cache, and "
            f"{u['tokens_out']:,} output tokens. Median wait {secs(u['median_ms'])}.")


def rest(tasks: list[dict]) -> list[str]:
    if not tasks:
        return []
    priced = [t["cost_usd"] for t in tasks if t["cost_usd"] is not None]
    both = {"cost_usd": sum(priced) if priced else None, "unpriced": sum(t["unpriced"] for t in tasks)}
    return [f"- and {count(len(tasks), 'more task')}: {cost(both)}, {calls(sum(t['calls'] for t in tasks))}"]


def usage_part(q: dict) -> list[str]:
    u = q["usage"]
    if not u["calls"]:
        return [f"Token use and cost: no result. No AI call is logged in this database yet ({LOG}).", "", NOT_LOGGED]
    return [f"Token use and cost of the app's own AI calls ({LOG}):", totals(u),
            "Evaluations and model comparisons are included. Costs are worked out from list prices, not from a bill.",
            "", "By task, highest cost first:", *(task_line(t) for t in u["tasks"][:LISTED]), *rest(u["tasks"][LISTED:]),
            "", NOT_LOGGED]


# --- Golden score -------------------------------------------------------------------------

def changed(s: dict) -> list[str]:
    return ([f"Prompts changed since that run, so the score is about older versions: {', '.join(s['changed_prompts'])}."]
            if s["changed_prompts"] else ["No prompt has changed since that run."])


def scored(s: dict) -> str:
    return (f"{s['passed']} of {s['total']} test questions passed. Run {s['label'] or 'golden-eval'}, "
            f"{day(s['finished_at'])}, code {s['commit'] or 'not recorded'}, cost {usd(s['cost_usd'])} "
            "(eval/results/golden-runs/).")


def golden_part(q: dict) -> list[str]:
    if not (s := q["score"]):
        return ["Golden score: no result. No full run is saved in eval/results/golden-runs/."]
    lines = [scored(s), *changed(s)]
    if split := by_who(q):
        lines.append(f"An AI model answered {split['model']} of the questions and passed {split['model_passed']}. Fixed "
                     f"rules and search answered the other {split['rules']} and passed {split['rules_passed']}.")
    lines += ["", "By topic:", *(f"- {t['topic']}: {t['passed']} of {t['total']}"
                                 for t in sorted(s["topics"], key=lambda t: -t["total"]))]
    if q["failures"]:
        lines += ["", "Why some failed:", *(f"- {f['title']} ({', '.join(x['id'] for x in f['scenarios'])}): "
                                            f"{f['explanation']}" for f in q["failures"])]
    return [*lines, "", "These questions also guided the work, so a new set could score lower. Each ran once."]


# --- Search and prompt injection ------------------------------------------------------------

def search_part(q: dict) -> list[str]:
    lines = []
    if r := q["retrieval"]:
        lines += [f"Document search: how many of the right documents it finds, over {r['questions']} test questions "
                  f"({r['source']}):",
                  *(f"- {m['method']}{' (used)' if m['method'] == r['method'] else ''}: {pct(m['recall_at_3'])} in the "
                    f"first 3 results (recall@3), {pct(m['recall_at_5'])} in the first 5 (recall@5)" for m in r["methods"]),
                  *(f"- Missed for {s['id']}: {', '.join(s['missed'])}" for s in r["scenarios"] if s["missed"]),
                  f"Embedding model now: {r['current_embedding_model']}, run locally. The report doesn't record when it "
                  "ran or with which embedding model.",
                  f"{r['questions']} questions are too few to separate close methods. Why this method: "
                  "docs/adr/0004-chunking-and-retrieval.md."]
    else:
        lines.append("Document search: no result. No readable report at eval/results/retrieval-recall.md.")
    lines.append("")
    if i := q["injection"]:
        lines += [f"Prompt injection: the AI obeyed an instruction planted in a source in {i['followed']} of {i['runs']} "
                  f"runs ({i['source']}):",
                  *(f"- Planted in {c['planted_in']} ({c['prompt_version']}, {model_name(c['model'])}): "
                    f"{c['followed_with_rule']} of {c['runs_with_rule']} with our rule against it, "
                    f"{c['followed_without_rule']} of {c['runs_without_rule']} without" for c in i["cases"]),
                  f"Only {count(len(i['cases']), 'planted text')}, so this shows that these didn't work, not that none "
                  "would." if not i["followed"] else f"Only {count(len(i['cases']), 'planted text')} were tried."]
    else:
        lines.append("Prompt injection: no result. No readable report at eval/results/prompt-injection.md.")
    return lines


# --- The summary --------------------------------------------------------------------------

def summary(q: dict) -> list[str]:
    lines = ["The app's own AI, for all projects together.", "", f"Models now (reasons: {ADR}):"]
    models: dict[str, list[str]] = {}
    for j in q["jobs"]:
        models.setdefault(j["model"], []).append(j["job"])
    lines += [f"- {model_name(m)}: {'; '.join(names)}" for m, names in models.items()]
    lines.append("Rule: the cheapest model that did the job well enough.")
    if never := [j["job"] for j in q["jobs"] if j["follows_adr"] is None]:
        lines.append(f"On the default model with no comparison behind it: {'; '.join(never)}.")
    if other := [f"{j['job']} (it chose {model_name(j['adr_model'])})" for j in q["jobs"] if j["follows_adr"] is False]:
        lines.append(f"Set differently from ADR 0007: {'; '.join(other)}.")

    u = q["usage"]
    lines += ["", f"Tokens and cost ({LOG}, evaluations included):"]
    if u["calls"]:
        lines += [totals(u), "Highest cost: " + "; ".join(f"{t['name']} {cost(t)}" for t in u["tasks"][:FEW])
                  + (f"; and {count(len(u['tasks']) - FEW, 'more task')}" if len(u["tasks"]) > FEW else "") + "."]
    else:
        lines.append("No result: no AI call is logged in this database yet.")
    lines.append(NOT_LOGGED)

    lines += ["", "Golden score:"]
    if s := q["score"]:
        lines.append(scored(s))
        if missed := [f"{t['topic']} {t['passed']} of {t['total']}" for t in s["topics"] if t["passed"] < t["total"]]:
            lines.append(f"Topics with a failure: {'; '.join(missed)}.")
        lines += changed(s)
    else:
        lines.append("No result: no full run is saved in eval/results/golden-runs/.")

    lines += ["", "Search and safety:"]
    if r := q["retrieval"]:
        lines.append(f"Right documents in the first 5 results (recall@5), over {r['questions']} questions: "
                     + ", ".join(f"{m['method']}{' (used)' if m['method'] == r['method'] else ''} {pct(m['recall_at_5'])}"
                                 for m in r["methods"]) + f" ({r['source']}).")
    else:
        lines.append("Search: no result in eval/results/retrieval-recall.md.")
    if i := q["injection"]:
        lines.append(f"Planted instructions obeyed: {i['followed']} of {i['runs']} runs ({i['source']}).")
    else:
        lines.append("Prompt injection: no result in eval/results/prompt-injection.md.")
    return [*lines, "", "For one part in detail, call get_ai_quality with part: models, usage, golden or search."]


PARTS = {"models": models_part, "usage": usage_part, "golden": golden_part, "search": search_part}
