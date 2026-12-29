"""Extract requirements from the current documents (W8-24): `uv run extract-requirements`.

One model call per document. The model sees the document's indexed passages, numbered from 1,
and returns requirements with actor, condition, dependencies, passage number and a short quote.

- Code maps the passage number to a chunk ID, so the model can't invent one (as in grounding.py).
- Three checks in code: the passage exists, the quote is in it, and every number in the statement
  or condition is in it. An item that fails is kept and marked UNSUPPORTED with the reasons.
- Only CURRENT documents are read. A paragraph that repeats in most of them is not sent.

The items are AI output for a person to read. They are not compared with requirements.csv, not
stored in the database and not approved. Results go to eval/extraction/requirements.json, and
`--report` rebuilds the report from that file for free. `--dry-run` shows the input and pays nothing.
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import Connection, text

from delivery_assurance.ac_generation import numbers_in
from delivery_assurance.db import get_engine
from delivery_assurance.llm import (PRICES_PER_MTOK, LLMRefusal, LLMResult, MalformedOutput, complete,
                                    model_for, trace)
from delivery_assurance.prompt_rules import SOURCE_IS_DATA

ROOT = Path(__file__).parents[2]
RESULTS = ROOT / "eval" / "extraction" / "requirements.json"
REPORT = ROOT / "eval" / "results" / "requirement-extraction.md"
EXPECTED = ROOT / "eval" / "labels" / "extraction_expected.csv"

TASK = "requirement-extraction"     # its own model: LLM_MODEL_REQUIREMENT_EXTRACTION (ADR 0007)
PROMPT_VERSION = "requirement-extraction@v1"
CHARS_PER_TOKEN = 4                 # rough, for the estimate only
EST_OUTPUT_TOKENS = 6000            # per document, thinking included; a guess, for the estimate only
MAX_COST = Decimal("1.00")          # a run estimated above this is refused

SUPPORTED, UNSUPPORTED = "SUPPORTED", "UNSUPPORTED"
NOT_SCORED = "Not scored yet"

INSTRUCTIONS = """\
You extract requirements from one document of a software delivery project. The
document is given as numbered passages: [1], [2], ...

A requirement is something the product, a team or a process must do, must not
do, may do under a condition, or must achieve. Skip descriptions of the document
itself, background, and examples that ask for nothing.

Return one item per requirement. Split a sentence that states several separate
requirements. When two passages state the same requirement, return it once, from
the passage that states it most fully.

For each item:
- statement: the requirement in one sentence. Keep the strength of the source:
  do not turn "should" or "may" into "must".
- kind: "functional" for behaviour of the product, "rule" for a business,
  security, governance or process rule, "non_functional" for a quality or target
  such as speed, availability or accessibility.
- actor: who or what must do it, in the words of the passage. null if the
  passage names none. Do not guess one.
- condition: when it applies, or the detail of the rule. null if none is stated.
- dependencies: what the passage says must exist or happen first, or what the
  requirement relies on, one short phrase each. Empty list if it states none.
- source: the number of the one passage the item comes from.
- quote: a short piece of that passage, copied exactly, that states the
  requirement. One unbroken piece: no "..." and no changed words.

Use only what the passages say. Do not add numbers, limits, actors or rules from
general knowledge. A document with no requirements gives an empty list.
""" + SOURCE_IS_DATA


# --- What the model returns ------------------------------------------------------

class ExtractedItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    statement: str
    kind: Literal["functional", "rule", "non_functional"]
    actor: str | None
    condition: str | None
    dependencies: list[str]
    source: int     # passage number; code turns it into a chunk ID
    quote: str


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ExtractedItem]


# --- What the model is given -----------------------------------------------------

@dataclass(frozen=True)
class Passage:
    chunk_id: str
    doc_id: str
    doc_title: str
    version: str
    section: str
    section_title: str
    page_start: int
    page_end: int
    body: str

    @property
    def citation(self) -> str:
        pages = f"p.{self.page_start}" + (f"-{self.page_end}" if self.page_end != self.page_start else "")
        return f"{self.doc_id} v{self.version} §{self.section} {pages} [{self.chunk_id}]"


def squash(s: str) -> str:
    return " ".join(s.split())


def load_passages(conn: Connection) -> dict[str, list[Passage]]:
    """Every indexed passage of the CURRENT reference documents, by document, in reading order."""
    docs: dict[str, list[Passage]] = {}
    for r in conn.execute(text("""
            SELECT c.chunk_id, c.document_id, split_part(c.heading, ' | ', 1), d.version, c.section,
                   c.section_title, c.page_start, c.page_end, c.body
            FROM doc_chunk c
            JOIN source_document d ON d.external_id = c.document_id
            JOIN project p ON p.id = d.project_id AND p.key = 'REFERENCE'
            WHERE d.status = 'CURRENT'
            ORDER BY c.document_id, c.id""")):
        docs.setdefault(r[1], []).append(Passage(*r))
    return docs


def paragraphs(body: str) -> list[str]:
    return [p for p in body.split("\n\n") if p.strip()]


def find_boilerplate(docs: dict[str, list[Passage]]) -> set[str]:
    """Paragraphs that are the same in more than half of the documents. Found by counting, so no
    phrase is written down here. The index already cuts paragraphs that repeat in 3 or more
    sections (chunking.py); this holds even if that changes."""
    seen = Counter(p for passages in docs.values()
                   for p in {squash(p) for x in passages for p in paragraphs(x.body)})
    return {p for p, n in seen.items() if n >= 2 and n > len(docs) / 2}


def without_boilerplate(passages: list[Passage], boilerplate: set[str]) -> list[Passage]:
    """The passages to send. One with nothing else in it is left out."""
    kept = []
    for x in passages:
        body = "\n\n".join(p for p in paragraphs(x.body) if squash(p) not in boilerplate)
        if body:
            kept.append(replace(x, body=body))
    return kept


def user_input(passages: list[Passage]) -> str:
    first = passages[0]
    return f"Document: {first.doc_id} {first.doc_title}\n\n" + "\n\n".join(
        f"[{n}] Section {x.section}: {x.section_title}\n{x.body}" for n, x in enumerate(passages, start=1))


# --- Checks ----------------------------------------------------------------------

def problems(item: ExtractedItem, passages: list[Passage]) -> list[str]:
    """Why an item isn't supported by the passage it cites. Empty if every check passed."""
    if not 1 <= item.source <= len(passages):
        return [f"It cites passage {item.source}, which the AI was never given."]
    body = passages[item.source - 1].body
    found = []
    if not item.quote.strip():
        found.append("It has no quote.")
    elif squash(item.quote) not in squash(body):
        found.append("The quote is not in the cited passage.")
    missing = numbers_in(f"{item.statement} {item.condition or ''}") - numbers_in(body)
    if missing:
        found.append(f"Not in the cited passage: {', '.join(sorted(missing))}.")
    return found


def checked(item: ExtractedItem, passages: list[Passage]) -> dict:
    """The item as saved: the model's own words, plus the citation and the result of the checks."""
    why = problems(item, passages)
    source = passages[item.source - 1] if 1 <= item.source <= len(passages) else None
    return {**item.model_dump(),
            "chunk_id": source and source.chunk_id, "section": source and source.section,
            "citation": source and source.citation,
            "support": UNSUPPORTED if why else SUPPORTED, "reasons": why}


# --- Extraction ------------------------------------------------------------------

def parse(result: LLMResult) -> Extraction:
    try:
        return Extraction.model_validate_json(result.text)
    except ValidationError as e:
        raise MalformedOutput(result, e) from e


@trace(TASK)
def extract(passages: list[Passage], **llm_options) -> dict:
    """One document, one call. Returns its record for the results file."""
    llm_options["model"] = llm_options.get("model") or model_for(TASK)
    result = complete(PROMPT_VERSION, INSTRUCTIONS, user_input(passages),
                      output_schema=Extraction.model_json_schema(), **llm_options)
    first = passages[0]
    return {"doc_id": first.doc_id, "title": first.doc_title, "version": first.version,
            "extracted_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "model": result.model, "prompt_version": result.prompt_version,
            "llm_call_id": result.call_id,
            "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
            "cache_read_tokens": result.cache_read_tokens, "cache_write_tokens": result.cache_write_tokens,
            "cost_usd": None if result.cost_usd is None else float(result.cost_usd),
            "passages_sent": len(passages),
            "items": [checked(i, passages) for i in parse(result).items]}


def estimate(passages: list[Passage], model: str) -> tuple[int, Decimal | None]:
    """Input tokens and cost of one call, roughly. None: no price is known for the model."""
    tokens = (len(INSTRUCTIONS) + len(json.dumps(Extraction.model_json_schema()))
              + len(user_input(passages))) // CHARS_PER_TOKEN
    prices = PRICES_PER_MTOK.get(model)
    return tokens, prices and (tokens * prices[0] + EST_OUTPUT_TOKENS * prices[1]) / 1_000_000


# --- Results file ----------------------------------------------------------------

def load_results(path: Path | None = None) -> list[dict]:
    """The saved documents, or none if nothing was extracted yet."""
    path = path or RESULTS
    return json.loads(path.read_text())["documents"] if path.exists() else []


def save(record: dict, path: Path | None = None) -> list[dict]:
    """Add one document, replacing its earlier result. Saved after each call, so a run that breaks
    halfway keeps what it paid for."""
    path = path or RESULTS
    docs = {d["doc_id"]: d for d in load_results(path)} | {record["doc_id"]: record}
    documents = [docs[k] for k in sorted(docs)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"documents": documents}, indent=2, ensure_ascii=False) + "\n")
    return documents


def run(docs: dict[str, list[Passage]], *, say: Callable[[str], None] = print,
        path: Path | None = None, **llm_options) -> list[str]:
    """Extract each document and save it. Returns the documents that failed; they keep any earlier
    result."""
    failed = []
    with trace(TASK):
        for doc_id, passages in docs.items():
            try:
                record = extract(passages, **llm_options)
            except (MalformedOutput, LLMRefusal) as e:
                failed.append(doc_id)
                say(f"{doc_id}: failed, cost ${e.result.cost_usd or 0:.4f}. {e}")
                continue
            save(record, path)
            bad = sum(i["support"] == UNSUPPORTED for i in record["items"])
            say(f"{doc_id}: {len(record['items'])} items, {bad} unsupported, ${record['cost_usd'] or 0:.4f}")
    return failed


# --- Scoring against the owner's expected answers --------------------------------

SAME = 0.5      # share of the expected words an item must contain to count as a match


def words(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", s.lower()))


def score(documents: list[dict], path: Path | None = None) -> dict | None:
    """How many expected requirements were found. None while the owner's file has no rows.

    A match is a supported item from the same document and section that has at least half of the
    expected words. It is a rough first pass: a person should read the misses."""
    with (path or EXPECTED).open(newline="") as f:
        expected = list(csv.DictReader(f))
    if not expected:
        return None
    items = [(d["doc_id"], i) for d in documents for i in d["items"] if i["support"] == SUPPORTED]

    def found(e: dict) -> bool:
        want = words(e["expected_requirement"])
        return bool(want) and any(
            doc == e["doc_id"].strip() and i["section"] == e["section"].strip().lstrip("§")
            and len(want & words(f"{i['statement']} {i['condition'] or ''}")) / len(want) >= SAME
            for doc, i in items)
    missed = [e for e in expected if not found(e)]
    return {"expected": len(expected), "found": len(expected) - len(missed), "missed": missed}


def score_text(result: dict | None) -> str:
    return NOT_SCORED if result is None else f"{result['found']} of {result['expected']} expected requirements found"


# --- Report ----------------------------------------------------------------------

def totals(documents: list[dict]) -> dict:
    items = [i for d in documents for i in d["items"]]
    costs = [d["cost_usd"] for d in documents]
    return {"items": len(items), "supported": sum(i["support"] == SUPPORTED for i in items),
            "unsupported": sum(i["support"] == UNSUPPORTED for i in items),
            "no_actor": sum(i["actor"] is None for i in items),
            "kinds": Counter(i["kind"] for i in items),
            "cost_usd": None if None in costs else sum(costs)}


def listed(values: Iterable[str]) -> str:
    return ", ".join(sorted(set(values)))


def report(documents: list[dict], scored: dict | None) -> str:
    t = totals(documents)
    cost = "not known" if t["cost_usd"] is None else f"${t['cost_usd']:.4f}"
    lines = [
        "# Requirement extraction (W8-24)", "",
        "An AI model read the current documents and listed the requirements it found. This is AI output. "
        "Nobody approved it, it is not part of the project's requirements, and it was not compared with "
        "`requirements.csv`.", "",
        f"- Model: {listed(d['model'] for d in documents)}",
        f"- Prompt: {listed(d['prompt_version'] for d in documents)}",
        f"- Date: {listed(d['extracted_at'][:10] for d in documents)}",
        f"- Tokens: {sum(d['input_tokens'] + d['cache_read_tokens'] + d['cache_write_tokens'] for d in documents):,}"
        f" in, {sum(d['output_tokens'] for d in documents):,} out",
        f"- Cost of the saved results: {cost}",
        f"- Items: {t['items']}, of which {t['supported']} supported and {t['unsupported']} unsupported",
        "- Kinds: " + (", ".join(f"{n} {k.replace('_', '-')}" for k, n in t["kinds"].most_common()) or "none"),
        f"- Items with no actor named: {t['no_actor']}",
        f"- Score against expected answers: {score_text(scored)}", "",
        "## By document", "",
        "| Document | Passages read | Items | Supported | Unsupported | Cost |", "|---|--:|--:|--:|--:|--:|"]
    for d in documents:
        one = totals([d])
        price = "not known" if d["cost_usd"] is None else f"${d['cost_usd']:.4f}"
        lines.append(f"| {d['doc_id']} {d['title']} | {d['passages_sent']} | {one['items']} | "
                     f"{one['supported']} | {one['unsupported']} | {price} |")
    lines += ["", "## Unsupported items", ""]
    bad = [(d, i) for d in documents for i in d["items"] if i["support"] == UNSUPPORTED]
    lines += [f"- {d['doc_id']}: {i['statement']} **{' '.join(i['reasons'])}**" for d, i in bad] or ["None."]
    lines += ["", "## One sample per document", "", "The first supported item of each document, not a chosen one.", ""]
    for d in documents:
        i = next((i for i in d["items"] if i["support"] == SUPPORTED), None)
        if i is None:
            lines += [f"- **{d['doc_id']}**: no supported item"]
            continue
        lines += [f"- **{d['doc_id']}** ({i['kind'].replace('_', '-')}): {i['statement']}",
                  f"  - Actor: {i['actor'] or 'none named'}. Depends on: {'; '.join(i['dependencies']) or 'nothing stated'}",
                  f"  - \"{squash(i['quote'])}\" {i['citation']}"]
    lines += ["", "## Limits", "",
              "- \"Supported\" means the quote and the numbers are in the cited passage. It does not mean that the "
              "statement says the same as the quote, or that the kind, actor and dependencies are right. A person has to read them.",
              "- An item can sound stronger than its source. The AI sometimes writes \"must\" where a table or a "
              "description doesn't say it. No check looks for this.",
              "- The checks can't see a requirement the model missed. Only the expected answers can show that.",
              "- Each document was read alone, so a link between two documents is not found, and the same rule can "
              "appear under two documents.",
              "- Each document was read once. Another run can give different items.", ""]
    return "\n".join(lines)


def write_report() -> str:
    documents = load_results()
    if not documents:
        sys.exit("No saved results. Run extract-requirements first (paid; try --dry-run).")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report(documents, score(documents)))
    t = totals(documents)
    return (f"{t['items']} items: {t['supported']} supported, {t['unsupported']} unsupported. "
            f"{score_text(score(documents))}. Report: {REPORT.relative_to(ROOT)}")


# --- Command ---------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Extract requirements from the current documents (paid).")
    parser.add_argument("--doc", action="append", metavar="DOC-01", help="only this document; can be repeated")
    parser.add_argument("--dry-run", action="store_true", help="show the input and estimated cost; pays nothing")
    parser.add_argument("--report", action="store_true", help="rebuild the report from saved results; free")
    args = parser.parse_args()
    if args.report:
        print(write_report())
        return

    with get_engine().connect() as conn:
        every = load_passages(conn)
    if unknown := sorted(set(args.doc or []) - set(every)):
        sys.exit(f"Not a current document: {', '.join(unknown)}. Choose from {', '.join(every)}.")
    boilerplate = find_boilerplate(every)       # counted over all of them, also with --doc
    docs = {k: without_boilerplate(v, boilerplate) for k, v in every.items() if not args.doc or k in args.doc}
    docs = {k: v for k, v in docs.items() if v}
    if not docs:
        sys.exit("Nothing to read. Has index-docs been run?")

    model = model_for(TASK)
    estimates = {k: estimate(v, model) for k, v in docs.items()}
    costs = [c for _, c in estimates.values()]
    total = None if None in costs else sum(costs)
    if args.dry_run:
        for k, passages in docs.items():
            print(f"\n=== {k}: {len(passages)} passages, about {estimates[k][0]:,} input tokens ===\n")
            print(user_input(passages))
        print(f"\nRepeated paragraphs left out: {len(boilerplate)}")
    print(f"{len(docs)} call(s) to {model}, about {sum(n for n, _ in estimates.values()):,} input tokens. Estimated cost: "
          + ("not known" if total is None else f"${total:.4f}")
          + f" (assumes {EST_OUTPUT_TOKENS:,} output tokens per document).")
    if args.dry_run:
        return
    if total is None or total > MAX_COST:
        sys.exit(f"Stopped: the estimate must be known and at most ${MAX_COST}.")
    failed = run(docs, model=model)
    if load_results():
        print(write_report())
    if failed:
        sys.exit(f"Failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
