"""Conflicts between current documents (W8-23): `uv run find-conflicts`.

Finds statements in the current documents that contradict each other, cites both sides and
suggests a question for the requirement owner. It never says which side is right.

1. Split    code: each current passage becomes statements (a sentence, or a table row).
2. Clean    code: text found in most of the documents is dropped. The same text in two documents
            is compared once, and every place it appears is kept.
3. Pair     code: each statement with its closest statements from other passages, by the local
            embeddings (free). TOP_K and MIN_SIMILARITY bound the number of pairs.
4. Compare  the LLM labels each pair, in batches, and quotes both sides.
5. Check    code: both quotes are in their own passage and the passages differ. An answer that
            fails is kept and marked UNSUPPORTED.

Planted cases (eval/conflicts/planted.json) show whether step 4 can see a conflict at all. They
are saved and reported apart from the real results.

    find-conflicts --dry-run    the pairs and the estimated cost; pays nothing
    find-conflicts --planted    only the planted cases (paid)
    find-conflicts              the real documents (paid)
    find-conflicts --report     rebuild the report from the saved results; free
"""

import argparse
import hashlib
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import Connection, text

from delivery_assurance.db import get_engine
from delivery_assurance.embed import embed_passages
from delivery_assurance.golden import ROOT
from delivery_assurance.llm import (PRICES_PER_MTOK, LLMRefusal, LLMResult, MalformedOutput, complete,
                                    model_for, trace)
from delivery_assurance.prompt_rules import SOURCE_IS_DATA

PLANTED = ROOT / "eval" / "conflicts" / "planted.json"
RESULTS = ROOT / "eval" / "conflicts" / "results.json"
REPORT = ROOT / "eval" / "results" / "doc-conflicts.md"

TASK = "doc-conflicts"          # its own model: LLM_MODEL_DOC_CONFLICTS (ADR 0007)
PROMPT_VERSION = "doc-conflicts@v1"
TOP_K = 5                       # closest statements kept for each statement
MIN_SIMILARITY = 0.60           # cosine. Low on purpose: a missed pair is never seen again
REPEATED_SHARE = 0.5            # text in more than this share of the documents is boilerplate
BATCH = 10                      # pairs per call
MAX_COST = Decimal("0.50")      # a run estimated above this stops before paying
OUTPUT_TOKENS_PER_PAIR = 250    # for the estimate only, thinking included


# --- 1-2. Statements -------------------------------------------------------------

@dataclass(frozen=True)
class Passage:
    chunk_id: str
    document_id: str
    title: str
    kind: str
    body: str
    citation: str


@dataclass(frozen=True)
class Statement:
    text: str
    places: tuple[Passage, ...]     # every passage that says it word for word

    @property
    def passage(self) -> Passage:
        return self.places[0]


def flat(value: str) -> str:
    return " ".join(value.split())


def load_passages(conn: Connection) -> list[Passage]:
    """Every indexed passage of the current documents. Archived ones never leave the database."""
    rows = conn.execute(text("""
        SELECT c.chunk_id, c.document_id, c.section, c.section_title, c.kind, c.page_start, c.page_end,
               c.body, d.version
        FROM doc_chunk c
        JOIN source_document d ON d.external_id = c.document_id
        JOIN project p ON p.id = d.project_id AND p.key = 'REFERENCE'
        WHERE d.status = 'CURRENT' ORDER BY c.id"""))
    found = []
    for r in rows:
        pages = f"p.{r.page_start}" + (f"-{r.page_end}" if r.page_end != r.page_start else "")
        found.append(Passage(r.chunk_id, r.document_id, r.section_title, r.kind, r.body,
                             f"{r.document_id} v{r.version} §{r.section} {pages} [{r.chunk_id}]"))
    return found


def fingerprint(passages: list[Passage]) -> str:
    """Changes when the documents do, so a page can say that a saved result is out of date."""
    return hashlib.sha256("\n".join(f"{p.citation}\n{p.body}" for p in passages).encode()).hexdigest()[:16]


def split(passage: Passage) -> list[str]:
    """A table row or figure line stays whole; prose is cut into sentences."""
    lines = [flat(line) for line in passage.body.splitlines() if line.strip()]
    if passage.kind != "prose":
        return lines
    # A sentence may wrap over lines; a blank line always ends one.
    blocks = [flat(b) for b in re.split(r"\n\s*\n", passage.body) if b.strip()]
    return [s for b in blocks for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", b)]


def statements(passages: list[Passage]) -> tuple[list[Statement], list[str]]:
    """Unique statements, and the texts dropped because most documents repeat them."""
    places: dict[str, list[Passage]] = {}
    words: dict[str, str] = {}
    for p in passages:
        for s in split(p):
            key = s.casefold()
            words.setdefault(key, s)
            if p not in places.setdefault(key, []):
                places[key].append(p)
    documents = len({p.document_id for p in passages})
    kept, dropped = [], []
    for key, where in places.items():
        if len({p.document_id for p in where}) > max(1, REPEATED_SHARE * documents):
            dropped.append(words[key])
        else:
            kept.append(Statement(words[key], tuple(where)))
    return kept, dropped


# --- 3. Pairs --------------------------------------------------------------------

@dataclass(frozen=True)
class Pair:
    id: str
    a: Statement
    b: Statement
    similarity: float


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))     # embed_passages returns length-1 vectors


def make_pairs(found: list[Statement], embed=embed_passages, top_k: int = TOP_K,
               min_similarity: float = MIN_SIMILARITY) -> list[Pair]:
    """Each statement with its top_k closest from other passages: at most top_k x statements."""
    vectors = embed([s.text for s in found]) if found else []
    chosen: dict[tuple[int, int], float] = {}
    for i, s in enumerate(found):
        here = {p.chunk_id for p in s.places}
        near = [(cosine(vectors[i], vectors[j]), j) for j, other in enumerate(found)
                if j != i and here.isdisjoint(p.chunk_id for p in other.places)]
        for score, j in sorted(near, key=lambda n: (-n[0], n[1]))[:top_k]:
            if score >= min_similarity:
                chosen[min(i, j), max(i, j)] = score
    ranked = sorted(chosen.items(), key=lambda c: (-c[1], c[0]))
    return [Pair(f"R{n}", found[i], found[j], round(score, 3)) for n, ((i, j), score) in enumerate(ranked, 1)]


def load_planted(path: Path | None = None) -> tuple[dict, list[Pair]]:
    data = json.loads((path or PLANTED).read_text())
    pairs = []
    for c in data["cases"]:
        sides = [Statement(c[s]["text"], (Passage(
            f"{c['id']}{s}", "PLANTED", c[s]["title"], "prose", c[s]["text"],
            f"planted case {c['id']}, side {s.upper()}"),)) for s in ("a", "b")]
        va, vb = embed_passages([s.text for s in sides])
        pairs.append(Pair(c["id"], *sides, round(cosine(va, vb), 3)))
    return data, pairs


# --- 4. Compare ------------------------------------------------------------------

INSTRUCTIONS = """\
You compare pairs of statements from a software team's current project
documents and find the ones that contradict each other. Each side of a pair
shows its section title, the statement, and the passage the statement is from.

For each pair, choose one verdict:
- CONFLICT: both statements are about the same subject under the same
  conditions, and they can't both be true or both be followed.
- DIFFERENT_WORDING: they say the same thing in other words.
- DIFFERENT_SCOPE: they are about the same topic, but for different users,
  operations or conditions, or one adds detail or a stricter rule that can be
  followed together with the other.
- UNRELATED: they are about different things.

Rules:
- Use only the text given. If they conflict only when you assume something the
  text doesn't say, it is not a CONFLICT.
- Never say or suggest which side is right.
- quote_a and quote_b: a short piece copied word for word from that side's
  passage, showing what the verdict rests on. Don't shorten it with "..." and
  don't join separate pieces.
- reason: one or two short, plain sentences.
- question: for a CONFLICT, one neutral question for the requirement owner
  that would settle it. For any other verdict, an empty string.

Return exactly one item per pair, with the pair's number.
""" + SOURCE_IS_DATA

Label = Literal["CONFLICT", "DIFFERENT_WORDING", "DIFFERENT_SCOPE", "UNRELATED"]


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pair: int
    verdict: Label
    reason: str
    quote_a: str
    quote_b: str
    question: str


class Comparisons(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[Comparison]


def batch_input(pairs: list[Pair]) -> str:
    """Pairs by number only. The model isn't told which document a side is from, or that a case
    is planted."""
    def side(name: str, s: Statement) -> str:
        return (f"{name} (section: {s.passage.title})\nStatement: {s.text}\n"
                f"Passage: {flat(s.passage.body)}")
    return "\n\n".join(f"### Pair {n}\n{side('A', p.a)}\n\n{side('B', p.b)}"
                       for n, p in enumerate(pairs, 1))


def batches(pairs: list[Pair]) -> list[list[Pair]]:
    return [pairs[i:i + BATCH] for i in range(0, len(pairs), BATCH)]


def estimate(pairs: list[Pair], model: str) -> Decimal | None:
    """About 4 characters per token. None if the model has no known price."""
    if model not in PRICES_PER_MTOK:
        return None
    price_in, price_out, *_ = PRICES_PER_MTOK[model]
    tokens_in = sum(len(INSTRUCTIONS) + len(batch_input(b)) for b in batches(pairs)) // 4
    return (tokens_in * price_in + len(pairs) * OUTPUT_TOKENS_PER_PAIR * price_out) / 1_000_000


# --- 5. Check --------------------------------------------------------------------

def check(pair: Pair, c: Comparison) -> list[str]:
    """What is wrong with an answer, in words. An empty list means it is supported."""
    problems = []
    for name, quote, s in (("first", c.quote_a, pair.a), ("second", c.quote_b, pair.b)):
        if not quote.strip():
            problems.append(f"No quote from the {name} passage.")
        elif flat(quote) not in flat(s.passage.body):
            problems.append(f"The {name} quote is not in its passage.")
        if not s.passage.citation:
            problems.append(f"The {name} side has no citation.")
    if pair.a.passage.chunk_id == pair.b.passage.chunk_id:
        problems.append("Both sides come from the same passage.")
    if c.verdict == "CONFLICT" and not c.question.strip():
        problems.append("No question to ask.")
    return problems


def as_item(pair: Pair, c: Comparison | None, error: str = "") -> dict:
    """One saved row. A pair without an answer is kept too, so nothing goes missing unseen."""
    def side(s: Statement, quote: str) -> dict:
        return {"citation": s.passage.citation, "statement": s.text, "quote": quote,
                "also_in": [p.citation for p in s.places[1:]]}
    problems = check(pair, c) if c else [error or "The AI gave no answer for this pair."]
    return {"pair": pair.id, "similarity": pair.similarity,
            "verdict": c.verdict if c else None,
            "status": "NO_ANSWER" if not c else "UNSUPPORTED" if problems else "SUPPORTED",
            "problems": problems, "reason": c.reason if c else "", "question": c.question if c else "",
            "a": side(pair.a, c.quote_a if c else ""), "b": side(pair.b, c.quote_b if c else "")}


def compare_batch(pairs: list[Pair], **llm_options) -> tuple[list[dict], LLMResult]:
    """One call. A refusal or an unreadable reply costs money too, so its pairs are kept as unanswered."""
    try:
        result = complete(PROMPT_VERSION, INSTRUCTIONS, batch_input(pairs),
                          output_schema=Comparisons.model_json_schema(), **llm_options)
        try:
            items = Comparisons.model_validate_json(result.text).items
        except ValidationError as e:
            raise MalformedOutput(result, e) from e
    except (LLMRefusal, MalformedOutput) as e:
        return [as_item(p, None, f"The AI call failed: {type(e).__name__}.") for p in pairs], e.result
    given: dict[int, Comparison] = {}
    for c in items:
        # Two answers for one pair: keep the conflict, so a person sees it.
        if c.pair not in given or c.verdict == "CONFLICT":
            given[c.pair] = c
    return [as_item(p, given.get(n)) for n, p in enumerate(pairs, 1)], result


@trace(TASK)
def compare(pairs: list[Pair], *, model: str, workers: int = 4, **llm_options) -> dict:
    """Every pair, compared and checked, with what it cost."""
    # A new thread has no trace of its own: copy this one so all calls are added up together.
    with ThreadPoolExecutor(workers) as pool:
        jobs = [pool.submit(copy_context().run, compare_batch, b, model=model, **llm_options)
                for b in batches(pairs)]
        done = [j.result() for j in jobs]
    calls = [result for _, result in done]
    costs = [r.cost_usd for r in calls]
    return {"date": datetime.now(UTC).isoformat(timespec="seconds"),
            "model": calls[0].model if calls else model, "prompt_version": PROMPT_VERSION,
            "calls": len(calls), "call_ids": [r.call_id for r in calls],
            "input_tokens": sum(r.input_tokens + r.cache_read_tokens + r.cache_write_tokens for r in calls),
            "output_tokens": sum(r.output_tokens for r in calls),
            "cost_usd": None if None in costs else float(sum(costs, Decimal(0))),
            "pairs": len(pairs), "items": [i for items, _ in done for i in items]}


# --- Saved results and report ----------------------------------------------------

def load_results(path: Path | None = None) -> dict:
    path = path or RESULTS
    return json.loads(path.read_text()) if path.exists() else {"real": None, "planted": None}


def save_results(part: Literal["real", "planted"], run: dict, path: Path | None = None) -> dict:
    """Replaces one part and leaves the other as it was."""
    path = path or RESULTS
    results = {**load_results(path), part: run}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    return results


def conflicts(run: dict | None) -> list[dict]:
    """Every pair called a conflict, supported ones first."""
    return sorted((i for i in run["items"] if i["verdict"] == "CONFLICT"),
                  key=lambda i: i["status"] != "SUPPORTED") if run else []


def outcome(item: dict) -> str:
    """How a planted case went: a conflict was CAUGHT or MISSED; a lookalike was CLEARED or is a
    FALSE_ALARM. A caught conflict needs quotes that pass the check."""
    if item["status"] == "NO_ANSWER":
        return "NO_ANSWER"
    said = item["verdict"] == "CONFLICT"
    if item["expected"] == "CONFLICT":
        return "CAUGHT" if said and item["status"] == "SUPPORTED" else "MISSED"
    return "FALSE_ALARM" if said else "CLEARED"


def summary(run: dict) -> dict:
    items = run["items"]
    return {"verdicts": Counter(i["verdict"] for i in items if i["verdict"]),
            "unsupported": sum(i["status"] == "UNSUPPORTED" for i in items),
            "no_answer": sum(i["status"] == "NO_ANSWER" for i in items),
            "outcomes": Counter(outcome(i) for i in items if "expected" in i),
            "planted_conflicts": sum(i.get("expected") == "CONFLICT" for i in items),
            "lookalikes": sum(i.get("expected", "CONFLICT") != "CONFLICT" for i in items)}


def money(run: dict) -> str:
    return "not known" if run["cost_usd"] is None else f"${run['cost_usd']:.4f}"


def report(results: dict) -> str:
    real, planted = results["real"], results["planted"]
    out = ["# Conflicts between current documents", "",
           "Written by `find-conflicts --report` from `eval/conflicts/results.json`. The AI flags; the",
           "requirement owner decides. No one has checked these results by hand yet.", "", "## Real documents", ""]
    if not real:
        out += ["Not run yet."]
    else:
        s, found = summary(real), conflicts(real)
        out += [f"- Compared {real['pairs']} pairs from {real['statements']} statements in {real['documents']} documents.",
                f"- Flagged as conflicts: {len(found)}.",
                "- Other answers: " + ", ".join(f"{k.replace('_', ' ').lower()} {n}" for k, n in
                                                sorted(s["verdicts"].items()) if k != "CONFLICT") + ".",
                f"- Answers that failed the quote check: {s['unsupported']}. Pairs with no answer: {s['no_answer']}."]
        for i in found:
            out += ["", f"### {i['pair']}: to check by hand ({i['status'].lower()})", ""]
            for side in (i["a"], i["b"]):
                also = f" (also in {', '.join(side['also_in'])})" if side["also_in"] else ""
                out += [f"- “{side['quote']}” {side['citation']}{also}"]
            out += [f"- Why: {i['reason']}", f"- Ask: {i['question']}"]
            out += [f"- Problem: {p}" for p in i["problems"]]
    out += ["", "## Planted cases (synthetic, not from the dataset)", ""]
    if not planted:
        out += ["Not run yet."]
    else:
        s = summary(planted)
        o = s["outcomes"]
        out += [f"- Conflicts caught: {o['CAUGHT']} of {s['planted_conflicts']}.",
                f"- False alarms: {o['FALSE_ALARM']} of {s['lookalikes']} lookalikes.",
                f"- Pairs with no answer: {s['no_answer']}.", "",
                "| Case | About | Expected | Answer | Quote check | Result | Similarity |", "|---|---|---|---|---|---|---|"]
        out += [f"| {i['pair']} | {i['kind']} | {i['expected']} | {i['verdict'] or 'none'} | {i['status']} "
                f"| {outcome(i)} | {i['similarity']:.2f} |" for i in planted["items"]]
    out += ["", "## Runs", "", "| Part | Date (UTC) | Model | Prompt | Calls | Tokens in / out | Cost |",
            "|---|---|---|---|---|---|---|"]
    out += [f"| {name} | {r['date'][:16].replace('T', ' ')} | {r['model']} | {r['prompt_version']} | {r['calls']} "
            f"| {r['input_tokens']:,} / {r['output_tokens']:,} | {money(r)} |"
            for name, r in (("Real", real), ("Planted", planted)) if r]
    out += ["", "## Limits", "",
            "- Six planted cases are a tiny sample. They show that the check can work, not how often it does.",
            "- Claude wrote the planted cases and a Claude model judged them, so they share blind spots.",
            "- Planted pairs go straight to the AI. The table shows their similarity, but they don't test",
            "  whether a real conflict would be paired.",
            f"- Only close statements are compared: the {TOP_K} nearest to each, at a similarity of {MIN_SIMILARITY:.2f}",
            "  or more. A conflict between statements that look unalike is missed.",
            "- Statements in the same passage are not compared, nor are conflicts that need three statements.",
            "- Each pair was judged once. An answer can change between runs."]
    return "\n".join(out) + "\n"


# --- Command line ----------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Find statements in the current documents that contradict each other.")
    how = parser.add_mutually_exclusive_group()
    how.add_argument("--dry-run", action="store_true", help="show the pairs and the estimated cost; pay nothing")
    how.add_argument("--planted", action="store_true", help="run only the planted cases (paid)")
    how.add_argument("--report", action="store_true", help="rebuild the report from saved results; free")
    parser.add_argument("--model", help="default: LLM_MODEL_DOC_CONFLICTS, else the default model")
    args = parser.parse_args()

    if args.report:
        REPORT.write_text(report(load_results()))
        print(f"wrote {REPORT.relative_to(ROOT)}")
        return

    model = args.model or model_for(TASK)
    if args.planted:
        data, pairs = load_planted()
        about = {"label": data["label"]}
    else:
        with get_engine().connect() as conn:
            passages = load_passages(conn)
        found, dropped = statements(passages)
        pairs = make_pairs(found)
        about = {"documents": len({p.document_id for p in passages}), "passages": len(passages),
                 "statements": len(found), "repeated_text_dropped": dropped, "top_k": TOP_K,
                 "min_similarity": MIN_SIMILARITY, "fingerprint": fingerprint(passages)}
        print(f"{about['documents']} documents, {len(passages)} passages, {len(found)} statements, "
              f"{len(dropped)} repeated texts dropped")
    cost = estimate(pairs, model)
    print(f"{len(pairs)} pairs in {len(batches(pairs))} calls to {model}, "
          f"about {'an unknown cost' if cost is None else f'${cost:.4f}'}")
    if args.dry_run:
        for p in pairs:
            print(f"\n{p.id}  {p.similarity:.3f}\n  A {p.a.passage.citation}: {p.a.text}\n"
                  f"  B {p.b.passage.citation}: {p.b.text}")
        return
    if cost is None or cost > MAX_COST:
        parser.error(f"stopped before paying: the estimate must be known and at most ${MAX_COST}")

    run = {**compare(pairs, model=model), **about}
    if args.planted:
        for item, case in zip(run["items"], data["cases"], strict=True):
            item |= {"kind": case["kind"], "expected": case["expected"]}
    results = save_results("planted" if args.planted else "real", run)
    REPORT.write_text(report(results))
    print(f"{len(conflicts(run))} flagged as conflicts, cost {money(run)}. Wrote {REPORT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
