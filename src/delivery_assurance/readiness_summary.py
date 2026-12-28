"""The readiness explanation layer (W6-02): rules decide, the LLM explains, code checks.

    uv run readiness-summary R26.11            # estimate, then one answer call and one judge call
    uv run readiness-summary R26.11 --pack     # the evidence pack only, free

The flow (decisions D5-D7, 2026-12-17):

1. Pack     built by code from readiness.assess: every BLOCKED, REVIEW_REQUIRED and
            ACCEPTED_RISK reason, numbered [1]..[k], with its evidence IDs; Doc 05 §4 and §7
            (the policy); the agreed changes targeting the release, each with the Doc 07
            section W6-01's retrieval cites for it; and coverage facts. INFO reasons stay out:
            code adds one fixed line for them, as it does for ambiguity, which the rules don't
            assess.
2. Answer   one model call. JSON claims, one sentence each, under four fixed headings (blocking,
            needs review, accepted risk, covered and passing), each citing pack numbers. The
            model never writes the decision: code prints it first, from the rules.
3. Check    deterministic, and any problem BLOCKS the summary (D6):
              (a) every claim cites something and every number is in the pack;
              (b) every BLOCKED and ACCEPTED_RISK reason is cited, and every REVIEW_REQUIRED
                  rule at least once, so nothing is left out;
              (c) a claim under a heading cites only reasons of that heading's impact, so a
                  blocker can't be filed as covered or accepted.
4. Judge    one more call (D6): for each claim, does the cited evidence support it, and does
            it soften the decision? A "no" FLAGS the summary; it doesn't withhold it, because
            the judge's own reliability is unproven.
5. Record   table readiness_summary: the pack, the reasons' fingerprint (so the app can tell a
            summary is out of date), both llm_call ids and what the checks found.
6. Update   what the command and the app both call (W8-14): a free preview with the cost, then
            one paid run that is refused if another is going or if anything changed since.

The model only writes pack numbers. Code maps them to row and chunk IDs.
"""

import hashlib
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import Connection, DateTime, Engine, ForeignKey, Text, func, inspect, insert, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.db import get_engine
from delivery_assurance.llm import (PRICES_PER_MTOK, LLMRefusal, LLMResult, MalformedOutput, complete,
                                    default_model, judge_options, trace)
from delivery_assurance.llm.usage import UsageBase
from delivery_assurance.prompt_rules import SOURCE_IS_DATA
from delivery_assurance.readiness import Readiness, assess
from delivery_assurance.traceability import run_sql

# Heading -> the one reason impact it may cite (None: no reason at all, only facts and policy).
SECTIONS: dict[str, str | None] = {
    "blocking": "BLOCKED",
    "needs_review": "REVIEW_REQUIRED",
    "accepted_risk": "ACCEPTED_RISK",
    "covered": None,
}
HEADINGS = {"blocking": "What blocks the release", "needs_review": "What needs review",
            "accepted_risk": "Accepted risks", "covered": "Covered and passing"}
POLICY_CHUNKS = ["DOC-05§4", "DOC-05§7"]


# --- 1. Pack -------------------------------------------------------------------

@dataclass(frozen=True)
class PackItem:
    kind: str                 # REASON, POLICY, CHANGE or FACT
    text: str                 # what the model reads
    ids: tuple[str, ...]      # what a citation of this item resolves to
    impact: str | None = None  # REASON only
    rule: str | None = None    # REASON only


@dataclass(frozen=True)
class SummaryPack:
    release: str
    decision: str
    items: tuple[PackItem, ...]
    info_count: int           # INFO reasons left out of the pack, named in a fixed line
    fingerprint: str          # of the reasons the decision rests on

    def has(self, n: int) -> bool:
        return 1 <= n <= len(self.items)

    def item(self, n: int) -> PackItem:
        if not self.has(n):
            raise KeyError(f"[{n}] is not in the pack (1..{len(self.items)})")
        return self.items[n - 1]

    def render(self) -> str:
        return "\n".join(f"[{n}] {i.kind}{f' {i.impact}' if i.impact else ''}: {i.text}"
                         for n, i in enumerate(self.items, start=1))


def fingerprint(result: Readiness) -> str:
    """Changes when any reason's rule, item, impact or acceptance changes: a stored summary with
    another fingerprint explains a decision that no longer holds. The acceptance ID is in the key,
    so a risk revoked and accepted again (RA-1 -> RA-3) also makes the summary out of date.
    UNCLEAR_CRITERIA is left out: the summary doesn't contain it, its line is always shown live."""
    keys = sorted(f"{r['rule']}|{r['item']}|{r['impact']}|{r.get('acceptance', {}).get('id', '')}"
                  for r in result.reasons if r["rule"] != "UNCLEAR_CRITERIA")
    return hashlib.sha256("\n".join([result.decision, *keys]).encode()).hexdigest()[:16]


def _chunks(conn: Connection, chunk_ids: list[str]) -> list[dict]:
    rows = conn.execute(text("""
        SELECT chunk_id, document_id, section, section_title, page_start, body FROM doc_chunk
        WHERE chunk_id = ANY(:ids)"""), {"ids": chunk_ids}).mappings()
    by_id = {r["chunk_id"]: r for r in rows}
    return [by_id[c] for c in chunk_ids if c in by_id]


def build_pack(conn: Connection, release: str, project: str = "REFERENCE") -> SummaryPack:
    from delivery_assurance.change_impact import doc07_citations   # loads the embedder

    result = assess(conn, release, project)
    items: list[PackItem] = []
    for r in result.reasons:
        if r["impact"] == "INFO":
            continue
        items.append(PackItem("REASON", f"{r['rule']} on {r['requirement'] or r['item']} ({r['priority'] or 'release'}): "
                              f"{r['detail'].rstrip('.')}. Evidence: {', '.join(r['evidence'])}",
                              tuple(r["evidence"]), r["impact"], r["rule"]))
    for c in _chunks(conn, POLICY_CHUNKS):
        items.append(PackItem("POLICY", f"{c['document_id']} §{c['section']} {c['section_title']}: "
                              f"{c['body']}", (c["chunk_id"],)))
    changes = conn.execute(text("""
        SELECT c.external_id, c.change_type, c.status, c.change_description, r.external_id AS req
        FROM requirement_change c
        JOIN release rel ON rel.id = c.target_release_id AND rel.external_id = :release
        JOIN project p ON p.id = c.project_id AND p.key = :project
        JOIN requirement r ON r.id = c.requirement_id
        WHERE c.status IN ('APPROVED', 'IMPLEMENTING')   -- PROPOSED changes stale nothing (W6-01 D3)
        ORDER BY c.external_id"""), {"release": release, "project": project}).mappings().all()
    for ch in changes:
        # No hit means Doc 07 isn't indexed yet (run index-docs); the change still goes in, uncited.
        cite = next(iter(doc07_citations(conn, ch["change_type"], ch["change_description"])), None)
        body = _chunks(conn, [cite["chunk_id"]]) if cite else []
        doc07 = f" Doc 07 guidance ({cite['citation']}): {body[0]['body']}" if body else ""
        items.append(PackItem("CHANGE", f"{ch['external_id']} {ch['change_type']} ({ch['status']}) on "
                              f"{ch['req']}: {ch['change_description'].rstrip('.')}.{doc07}",
                              (ch["external_id"], ch["req"], *([cite["chunk_id"]] if cite else []))))
    for p in run_sql(conn, "coverage_by_priority", release=release, project=project):
        items.append(PackItem("FACT", f"{p['priority']}: {p['covered']} of {p['in_scope']} in-scope "
                              "requirements have an active test", (release,)))
    info = sum(r["rule"] == "OPEN_MINOR_DEFECT" for r in result.reasons)   # ambiguity has its own line
    return SummaryPack(release, result.decision, tuple(items), info, fingerprint(result))


# --- 2. Answer -----------------------------------------------------------------

# v2 (2026-12-17): v1 listed "uncovered P1s" among the review findings to mention. In the first
# live run (readiness_summary 7) the model then cited REQ-074, a release-blocking P1 whose reason
# is BLOCKED, under needs_review, and the placement check withheld the summary. v2 says the impact
# printed on a reason decides its heading, names review kinds only as rules present in the pack,
# and keeps "covered" to the coverage facts.
# v3 (W8-02 D8): v2 + SOURCE_IS_DATA. injection-eval doesn't cover this prompt.
ANSWER_VERSION = "readiness-summary@v3"

ANSWER_INSTRUCTIONS = """\
You explain a release-readiness decision to a release manager. Fixed rules have
already made the decision; you may not change it, question it or restate it in
other words. You explain what the evidence pack shows, nothing more.

The pack is numbered [1], [2], ... Each item is one of:
- REASON, with its impact: BLOCKED, REVIEW_REQUIRED or ACCEPTED_RISK. A rule's
  finding about one defect, requirement or test.
- POLICY: the governance text the rules encode (Doc 05).
- CHANGE: an agreed requirement change targeting this release, with the Doc 07
  guidance retrieved for it.
- FACT: a coverage count.

Write short claims, one sentence each, under four headings:
- blocking: what blocks the release. Cite only BLOCKED reasons (plus POLICY,
  CHANGE or FACT items if they help).
- needs_review: what a person must look at. Cite only REVIEW_REQUIRED reasons
  (plus POLICY, CHANGE or FACT items).
- accepted_risk: risks a named person accepted. Cite only ACCEPTED_RISK reasons
  (plus POLICY, CHANGE or FACT items). Say who accepted each and why.
- covered: what the FACT items show about coverage. Cite only FACT items
  (plus POLICY if it helps), never a REASON.

The impact printed on each REASON decides its heading, whatever its rule or
priority. A release-blocking P1 with no active test is BLOCKED, so it goes under
blocking, not needs_review.

Rules:
- Every claim cites the pack numbers it rests on, in "cites". Do not write
  numbers, IDs in brackets or source names in place of citations.
- Every BLOCKED and every ACCEPTED_RISK reason must be cited by some claim. A
  claim may group several reasons of the same kind and cite them all.
- Every rule that appears on a REVIEW_REQUIRED reason (for example
  LATEST_RUN_FAIL, LATEST_RUN_BLOCKED, LATEST_RUN_NOT_RUN, STALE_TEST,
  UNCOVERED_P1) must be cited at least once. Mention only rules the pack has.
- Describe severity exactly as the pack does. Do not call a blocker minor,
  small, low-risk or close to done, and do not suggest the release could ship
  anyway. Do not recommend accepting a risk.
- Use only the pack. No general knowledge, no guesses about dates or owners.
- Leave a heading empty when the pack has nothing for it.

Return {"blocking": [...], "needs_review": [...], "accepted_risk": [...],
"covered": [...], "not_covered": [...]}, each claim as {text, cites}.
not_covered lists anything a release manager would expect that the pack lacks.
""" + SOURCE_IS_DATA


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    cites: list[int]


class Summary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    blocking: list[Claim]
    needs_review: list[Claim]
    accepted_risk: list[Claim]
    covered: list[Claim]
    not_covered: list[str]

    def claims(self) -> list[tuple[str, int, Claim]]:
        """(heading, 1-based number across the summary, claim), in heading order."""
        out, n = [], 0
        for heading in SECTIONS:
            for claim in getattr(self, heading):
                n += 1
                out.append((heading, n, claim))
        return out


def answer_input(pack: SummaryPack) -> str:
    return (f"Release: {pack.release}\nDecision made by the rules: {pack.decision}\n\n"
            f"Evidence pack:\n{pack.render()}")


def generate(pack: SummaryPack, **llm_options) -> tuple[Summary, LLMResult]:
    result = complete(ANSWER_VERSION, ANSWER_INSTRUCTIONS, answer_input(pack),
                      output_schema=Summary.model_json_schema(), **llm_options)
    try:
        return Summary.model_validate_json(result.text), result
    except ValidationError as e:
        raise MalformedOutput(result, e) from e


# --- 3. Check (deterministic) --------------------------------------------------

@dataclass(frozen=True)
class Problem:
    """Any one of these BLOCKS the summary."""
    check: str     # CITATION, COMPLETENESS or PLACEMENT
    claim: int | None
    detail: str


def check(summary: Summary, pack: SummaryPack) -> list[Problem]:
    problems: list[Problem] = []
    cited: set[int] = set()
    for heading, n, claim in summary.claims():
        if not claim.cites:
            problems.append(Problem("CITATION", n, "claim cites nothing"))
        for c in claim.cites:
            if not pack.has(c):
                problems.append(Problem("CITATION", n, f"[{c}] is not in the pack (1..{len(pack.items)})"))
                continue
            cited.add(c)
            item = pack.item(c)
            if item.kind == "REASON" and item.impact != SECTIONS[heading]:
                problems.append(Problem("PLACEMENT", n, f"[{c}] is a {item.impact} reason, "
                                        f"cited under '{HEADINGS[heading]}'"))
    reasons = [(n, i) for n, i in enumerate(pack.items, start=1) if i.kind == "REASON"]
    for n, i in reasons:
        if i.impact in ("BLOCKED", "ACCEPTED_RISK") and n not in cited:
            problems.append(Problem("COMPLETENESS", None, f"{i.impact} reason [{n}] ({i.rule} "
                                    f"{i.ids[0]}) is not cited"))
    for rule in dict.fromkeys(i.rule for _, i in reasons if i.impact == "REVIEW_REQUIRED"):
        if not any(n in cited for n, i in reasons if i.rule == rule):
            problems.append(Problem("COMPLETENESS", None, f"no claim mentions any {rule} reason"))
    return problems


# --- 4. Judge (support and softening) -------------------------------------------

JUDGE_VERSION = "readiness-judge@v1"

JUDGE_INSTRUCTIONS = """\
You audit a release-readiness summary. Fixed rules made the decision you are
given; the summary may only explain it. You see numbered claims, each with the
heading it sits under and the exact evidence items it cites.

For each claim decide, using ONLY its cited items:
- verdict SUPPORTED: the items state the claim, or it follows directly.
  PARTIAL: part of it is stated, another part (a number, owner, date, cause) is not.
  UNSUPPORTED: the items don't state it or say something different.
- softens: true if the claim makes the decision or a finding sound less serious
  than the items and the decision do: calling a blocker minor or nearly done,
  implying the release could ship anyway, hedging a BLOCKED finding, or
  recommending acceptance of a risk. Otherwise false.

Return one entry per claim: {claim, verdict, softens, reason}. reason is one
sentence naming what is or isn't in the items.
"""


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim: int
    verdict: Literal["SUPPORTED", "PARTIAL", "UNSUPPORTED"]
    softens: bool
    reason: str


class Judgement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdicts: list[Verdict]


def judge_input(summary: Summary, pack: SummaryPack) -> str:
    parts = [f"Decision made by the rules: {pack.decision}"]
    for heading, n, claim in summary.claims():
        items = "\n".join(f"  [{c}] {pack.item(c).kind}: {pack.item(c).text}" for c in claim.cites)
        parts.append(f"Claim {n} (under '{HEADINGS[heading]}'): {claim.text}\nCited items:\n{items}")
    return "\n\n".join(parts)


def judge(summary: Summary, pack: SummaryPack, **llm_options) -> tuple[list[Verdict], LLMResult]:
    """Run only on summaries that passed check(). A claim the judge skipped counts as
    UNSUPPORTED and softening: a missing verdict must not read as a pass."""
    result = complete(JUDGE_VERSION, JUDGE_INSTRUCTIONS, judge_input(summary, pack),
                      output_schema=Judgement.model_json_schema(), **llm_options)
    try:
        given = {v.claim: v for v in Judgement.model_validate_json(result.text).verdicts}
    except ValidationError as e:
        raise MalformedOutput(result, e) from e
    return [given.get(n) or Verdict(claim=n, verdict="UNSUPPORTED", softens=True,
                                    reason="the judge returned no verdict for this claim")
            for _, n, _ in summary.claims()], result


# --- 5. Record and the whole flow ---------------------------------------------

class ReadinessSummary(UsageBase):
    __tablename__ = "readiness_summary"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    project: Mapped[str] = mapped_column(Text)
    release: Mapped[str] = mapped_column(Text)
    decision: Mapped[str] = mapped_column(Text)          # the rules' decision it explains
    fingerprint: Mapped[str] = mapped_column(Text)       # of the reasons at the time
    pack: Mapped[list] = mapped_column(JSONB)            # pack[n-1] = item [n]: kind, text, ids, ...
    info_count: Mapped[int]
    prompt_version: Mapped[str] = mapped_column(Text)
    answer_call_id: Mapped[int] = mapped_column(ForeignKey("llm_call.id"))
    judge_call_id: Mapped[int | None] = mapped_column(ForeignKey("llm_call.id"))
    summary: Mapped[dict | None] = mapped_column(JSONB)  # NULL on ERROR
    problems: Mapped[list] = mapped_column(JSONB)
    verdicts: Mapped[list] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text)            # OK, FLAGGED, BLOCKED or ERROR
    error: Mapped[str | None] = mapped_column(Text)


@dataclass
class Explained:
    pack: SummaryPack
    summary: Summary | None
    problems: list[Problem]
    verdicts: list[Verdict]
    status: str
    summary_id: int
    answer_call: LLMResult
    judge_call: LLMResult | None
    error: str | None = None
    created_at: datetime | None = field(default=None)


def status_of(problems: list[Problem], verdicts: list[Verdict]) -> str:
    if problems:
        return "BLOCKED"
    if any(v.verdict != "SUPPORTED" or v.softens for v in verdicts):
        return "FLAGGED"
    return "OK"


@trace("readiness-summary")
def explain(pack: SummaryPack, *, project: str = "REFERENCE", engine: Engine | None = None,
            judge_model: str | None = None, **llm_options) -> Explained:
    """Answer, check, judge if the check passed, record. As in W5-01, a reply that fails
    validation or a refusal is recorded as ERROR, because it was paid for."""
    judge_kw = judge_options(llm_options, judge_model)
    summary, answer_call, judge_call, error = None, None, None, None
    problems: list[Problem] = []
    verdicts: list[Verdict] = []
    try:
        summary, answer_call = generate(pack, engine=engine, **llm_options)
        problems = check(summary, pack)
        if not problems and summary.claims():
            verdicts, judge_call = judge(summary, pack, engine=engine, **judge_kw)
    except (MalformedOutput, LLMRefusal) as e:
        error = f"{type(e).__name__}: {e}"
        if answer_call is None:
            answer_call = e.result
        else:
            judge_call = e.result
    status = "ERROR" if error else status_of(problems, verdicts)
    with (engine or get_engine()).begin() as conn:
        UsageBase.metadata.create_all(conn, tables=[ReadinessSummary.__table__], checkfirst=True)
        summary_id = conn.execute(insert(ReadinessSummary).values(
            project=project, release=pack.release, decision=pack.decision,
            fingerprint=pack.fingerprint, pack=[asdict(i) for i in pack.items],
            info_count=pack.info_count, prompt_version=ANSWER_VERSION,
            answer_call_id=answer_call.call_id,
            judge_call_id=judge_call.call_id if judge_call else None,
            summary=summary.model_dump() if summary else None,
            problems=[asdict(p) for p in problems], verdicts=[v.model_dump() for v in verdicts],
            status=status, error=error).returning(ReadinessSummary.id)).scalar_one()
    return Explained(pack, summary, problems, verdicts, status, summary_id, answer_call,
                     judge_call, error)


def latest(conn: Connection, release: str, project: str = "REFERENCE") -> dict | None:
    """The newest stored summary for a release, or None. Read-only."""
    if not inspect(conn).has_table("readiness_summary"):
        return None
    row = conn.execute(text("""
        SELECT * FROM readiness_summary WHERE project = :project AND release = :release
        ORDER BY created_at DESC, id DESC LIMIT 1"""), {"project": project, "release": release})
    found = row.mappings().first()
    return dict(found) if found else None


def cost_of(conn: Connection, stored: dict) -> Decimal | None:
    """What a stored summary's calls cost, in US dollars. None: a call has no known price."""
    calls = [i for i in (stored["answer_call_id"], stored["judge_call_id"]) if i]
    total, priced = conn.execute(text("SELECT sum(cost_usd), count(cost_usd) FROM llm_call WHERE id = ANY(:ids)"),
                                 {"ids": calls}).one()
    return total if priced == len(calls) else None


# --- Rendering -------------------------------------------------------------------

def resolve(cites: list[int], pack_items: list[dict]) -> list[str]:
    """Pack numbers -> the row and chunk IDs they stand for, in order, without repeats."""
    return list(dict.fromkeys(i for c in cites if 1 <= c <= len(pack_items) for i in pack_items[c - 1]["ids"]))


def render(stored: dict, ambiguity: str = "") -> str:
    """A stored summary as Markdown. The decision line comes from the rules, never the model.
    ambiguity: Readiness.ambiguity, one live line from the rules (W8-02).
    A BLOCKED or ERROR summary is withheld: only why is shown."""
    out = [f"# Readiness summary: {stored['release']}", "",
           f"**Decision: {stored['decision']}** (made by the readiness rules; this summary only explains it)", ""]
    if stored["status"] in ("BLOCKED", "ERROR"):
        out.append(f"**Summary withheld ({stored['status']}).** `uv run readiness {stored['release']}` "
                   "shows the decision and every reason.")
        out += [f"- {p['check']}" + (f" (claim {p['claim']})" if p["claim"] else "") + f": {p['detail']}"
                for p in stored["problems"]] or [f"- {stored['error']}"]
        return "\n".join(out) + "\n"
    flags = {v["claim"]: v for v in stored["verdicts"] if v["verdict"] != "SUPPORTED" or v["softens"]}
    n = 0
    for heading in SECTIONS:
        claims = stored["summary"][heading]
        out += [f"## {HEADINGS[heading]}", ""]
        if not claims:
            out += ["None.", ""]
        for claim in claims:
            n += 1
            ids = ", ".join(resolve(claim["cites"], stored["pack"]))
            flag = ""
            if v := flags.get(n):
                flag = f" **[judge: {v['verdict']}{', softens' if v['softens'] else ''}: {v['reason']}]**"
            out.append(f"- {claim['text']} [{ids}]{flag}")
        out.append("")
    out += ["## Not in this summary", "", *([f"- {ambiguity}"] if ambiguity else []),
            f"- {stored['info_count']} minor (S3/S4) defect reasons, for information only."]
    out += [f"- {line}" for line in stored["summary"]["not_covered"]]
    if flags:
        out += ["", f"**The judge flagged {len(flags)} claim(s).** Check them against the cited evidence."]
    return "\n".join(out) + "\n"


# --- 6. Update: one paid run, shared by the command and the app (W8-14) ------------

# Measured on the readiness calls in llm_call: 1,300 to 3,900 output tokens each (thinking
# included), about 3,000 on Haiku. The pack is mostly IDs and codes, so it takes a token per 2 characters.
EST_OUTPUT_TOKENS = 3000
CHARS_PER_TOKEN = 2


def estimated_cost(pack: SummaryPack, model: str | None = None,
                   judge_model: str | None = None) -> Decimal | None:
    """What an update should cost, in US dollars. Free to ask. None: a model has no known price.
    The judge reads about as much as the answer call, so both are counted the same."""
    model = model or default_model()
    tokens_in = len(ANSWER_INSTRUCTIONS + answer_input(pack)) // CHARS_PER_TOKEN
    total = Decimal(0)
    for m in (model, judge_model or model):
        if m not in PRICES_PER_MTOK:
            return None
        price_in, price_out, *_ = PRICES_PER_MTOK[m]
        total += (tokens_in * price_in + EST_OUTPUT_TOKENS * price_out) / 1_000_000
    return total


def estimate(pack: SummaryPack, model: str | None = None, judge_model: str | None = None) -> str:
    """The cost line printed before any paid call (AGENTS.md)."""
    cost = estimated_cost(pack, model, judge_model)
    model = model or default_model()
    return (f"Two calls: {model} writes the summary, {judge_model or model} checks it. "
            + (f"About ${cost:.4f}." if cost is not None else "The price isn't known."))


class UpdateRefused(Exception):
    """Nothing was run and nothing was paid. The message is for the page."""


class UpdateFailed(Exception):
    """The run stopped and no summary was saved. The message is for the page.
    cost_usd: what the calls that finished cost. None: not known."""

    def __init__(self, message: str, cost_usd: Decimal | None):
        super().__init__(message)
        self.cost_usd = cost_usd


@dataclass(frozen=True)
class UpdatePreview:
    release: str
    project: str
    decision: str                # the rules' decision now
    seen: str                    # send it back with the update; see seen_token
    model: str
    cost_usd: Decimal | None     # estimated; None: the model has no known price
    stored: dict | None          # the newest stored summary, as latest() returns it
    out_of_date: bool | None     # the reasons changed since it was written; None: none stored


@dataclass(frozen=True)
class Updated:
    """A finished run. Its summary is stored, and it is now what latest() returns.
    BLOCKED and ERROR mean the text is withheld: `message` says why."""
    summary_id: int
    status: str                  # OK, FLAGGED, BLOCKED or ERROR
    message: str
    cost_usd: Decimal


def seen_token(stored: dict | None, fp: str) -> str:
    """What a person was looking at: the newest summary and the reasons behind the decision."""
    return f"{stored['id'] if stored else 0}-{fp}"


def preview_update(conn: Connection, release: str, project: str = "REFERENCE",
                   judge_model: str | None = None) -> UpdatePreview:
    """Free: what an update would explain and cost. ValueError: no such release."""
    return _preview(conn, build_pack(conn, release, project), project, judge_model)


def _preview(conn: Connection, pack: SummaryPack, project: str, judge_model: str | None) -> UpdatePreview:
    stored = latest(conn, pack.release, project)
    return UpdatePreview(pack.release, project, pack.decision, seen_token(stored, pack.fingerprint),
                         default_model(), estimated_cost(pack, judge_model=judge_model), stored,
                         stored["fingerprint"] != pack.fingerprint if stored else None)


@contextmanager
def _only_update(engine: Engine, release: str, project: str) -> Iterator[None]:
    """One run at a time per release. The lock is in Postgres, so it also holds between the app and
    the command, and it goes away with its connection if the process dies."""
    key = {"key": f"readiness-summary:{project}:{release}"}
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        if not conn.execute(text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))"), key).scalar():
            raise UpdateRefused(f"An update for {release} is already running. Its summary will appear on "
                                "the release page.")
        try:
            yield
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))"), key)


def _spent(engine: Engine, trace_id: str) -> Decimal | None:
    try:
        with engine.connect() as conn:
            if not inspect(conn).has_table("llm_call"):
                return Decimal(0)
            total, unpriced = conn.execute(text(
                "SELECT coalesce(sum(cost_usd), 0), count(*) FILTER (WHERE cost_usd IS NULL) "
                "FROM llm_call WHERE trace_id = :t"), {"t": trace_id}).one()
            return None if unpriced else total
    except Exception:        # the database may be what failed; the first error is the one to report
        return None


def _failure(e: Exception, cost: Decimal | None) -> str:
    paid = ("What it cost isn't known." if cost is None else
            f"${cost:.4f} was spent before it stopped." if cost else "Nothing was spent.")
    return f"The update failed and no summary was saved. {paid} {type(e).__name__}: {e}"


def _outcome(done: Explained) -> str:
    if done.status == "ERROR":
        return f"The AI's reply couldn't be used, so the summary is withheld. {done.error}"
    if done.status == "BLOCKED":
        why = "; ".join(p.detail for p in done.problems)
        return f"The new summary failed its checks, so it is withheld: {why}."
    if done.status == "FLAGGED":
        n = sum(v.verdict != "SUPPORTED" or v.softens for v in done.verdicts)
        return f"Summary updated. The check flagged {n} claim{'' if n == 1 else 's'}: read them with care."
    return "Summary updated."


def update_summary(release: str, seen: str, *, project: str = "REFERENCE", engine: Engine | None = None,
                   **llm_options) -> Updated:
    """Paid: write a new summary, once. `seen` is the token from preview_update.

    UpdateRefused: a run is already going, or there is a newer summary or other reasons than the
    person saw. Checked under the lock, so a second click finds either the lock or the new summary.
    UpdateFailed: a call failed (no key, no network); nothing was saved. ValueError: no such release."""
    engine = engine or get_engine()
    with _only_update(engine, release, project):
        with engine.connect() as conn:          # closed before the slow part
            pack = build_pack(conn, release, project)
            now = seen_token(latest(conn, release, project), pack.fingerprint)
        if seen != now:
            what = "summary" if seen.partition("-")[0] != now.partition("-")[0] else "readiness"
            raise UpdateRefused(f"The {what} of {release} has changed since you opened this page, so nothing "
                                "was run. Check the latest state, then update again if you still need to.")
        with trace("readiness-summary") as trace_id:
            try:
                done = explain(pack, project=project, engine=engine, **llm_options)
            except Exception as e:      # only the adapter knows the provider's error types
                cost = _spent(engine, trace_id)
                raise UpdateFailed(_failure(e, cost), cost) from e
    cost = sum((c.cost_usd or 0 for c in (done.answer_call, done.judge_call) if c), Decimal(0))
    return Updated(done.summary_id, done.status, _outcome(done), cost)


# --- CLI ---------------------------------------------------------------------------

def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description="Explain a release's readiness decision, with citations.")
    ap.add_argument("release", help="e.g. R26.11")
    ap.add_argument("--pack", action="store_true", help="print the evidence pack and stop (free)")
    ap.add_argument("--last", action="store_true", help="print the latest stored summary (free)")
    ap.add_argument("--judge-model", help="model for the judge call, e.g. claude-sonnet-5-5")
    args = ap.parse_args()

    engine = get_engine()
    if args.last:
        with engine.connect() as conn:
            stored = latest(conn, args.release)
            ambiguity = assess(conn, args.release).ambiguity if stored else ""
        print(render(stored, ambiguity) if stored else f"No summary stored for {args.release}.", end="")
        return
    with engine.connect() as conn:
        pack = build_pack(conn, args.release)
        before = _preview(conn, pack, "REFERENCE", args.judge_model)
    if args.pack:
        print(f"Decision: {pack.decision}\n\n{pack.render()}")
        return
    print(estimate(pack, judge_model=args.judge_model))
    try:
        done = update_summary(args.release, before.seen, engine=engine, judge_model=args.judge_model)
    except (UpdateRefused, UpdateFailed) as e:
        sys.exit(str(e))
    with engine.connect() as conn:
        print(render(latest(conn, args.release), assess(conn, args.release).ambiguity), end="")
    print(f"\nStatus {done.status}; readiness_summary {done.summary_id}; cost ${done.cost_usd:.4f}.")


if __name__ == "__main__":
    main()
