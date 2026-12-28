"""Saved clarity labels for acceptance criteria (W8-02 D5): `uv run label-acs`.

Doc 05 §7 asks a readiness summary to name ambiguous requirements. Whether a criterion is clear is
a judgement about language, so a model makes it (W3-03), once per text, and the label is saved.
The readiness rules only read saved labels: the same labels always give the same reasons, and
assessing a release never calls a model.

    uv run label-acs R26.10             # rate the criteria in scope that have no label yet (paid)
    uv run label-acs --all --dry-run    # every release: how many, and the cost

A label belongs to the exact text the model saw (criterion and requirement), the prompt version
and the model that made it. When any of them changes, the old label no longer matches and the criterion counts as not
rated, so an old label never describes a new text. The newest label for a text wins.
"""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ARRAY, Connection, DateTime, Engine, ForeignKey, Index, Text, func, insert, inspect, text
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.ac_classifier import EST_COST, PROMPT_VERSION, TASK, classify_ac, user_input
from delivery_assurance.llm import LLMRefusal, MalformedOutput, model_for
from delivery_assurance.llm.usage import UsageBase

WORKERS = 8


class AcLabel(UsageBase):
    __tablename__ = "ac_label"
    __table_args__ = (Index("ix_ac_label_input_hash", "input_hash"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    input_hash: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    reasons: Mapped[list[str]] = mapped_column(ARRAY(Text))
    llm_call_id: Mapped[int] = mapped_column(ForeignKey("llm_call.id"))


@dataclass(frozen=True)
class Criterion:
    ac: str
    requirement: str
    priority: str
    ac_text: str
    req_text: str

    @property
    def input_hash(self) -> str:
        return hashlib.sha256(user_input(self.ac_text, self.req_text).encode()).hexdigest()


def in_scope(conn: Connection, release: str | None, project: str = "REFERENCE") -> list[Criterion]:
    """The criteria of every requirement in a release's scope; None means every release."""
    rows = conn.execute(text("""
        SELECT DISTINCT a.external_id, r.external_id AS requirement, r.priority, a.criterion,
               r.title || ': ' || coalesce(r.description, '') AS req_text
        FROM release_scope rs
        JOIN release rel ON rel.id = rs.release_id
        JOIN project p ON p.id = rel.project_id AND p.key = :project
        JOIN requirement r ON r.id = rs.requirement_id
        JOIN acceptance_criterion a ON a.requirement_id = r.id
        WHERE rs.in_scope AND (CAST(:release AS text) IS NULL OR rel.external_id = :release)
        ORDER BY r.priority, requirement, a.external_id"""), {"release": release, "project": project})
    return [Criterion(*r) for r in rows]


def saved(conn: Connection, hashes: list[str]) -> dict[str, dict]:
    """input_hash -> its newest label from the current prompt and model. No table yet means no labels."""
    if not hashes or not inspect(conn).has_table("ac_label"):
        return {}
    rows = conn.execute(text("""
        SELECT DISTINCT ON (l.input_hash) l.input_hash, l.label, l.reasons
        FROM ac_label l JOIN llm_call c ON c.id = l.llm_call_id
        WHERE l.input_hash = ANY(:h) AND l.prompt_version = :v AND c.model = :m
        ORDER BY l.input_hash, l.id DESC"""), {"h": hashes, "v": PROMPT_VERSION, "m": model_for(TASK)}).mappings()
    return {r["input_hash"]: dict(r) for r in rows}


def unclear_criteria(conn: Connection, release: str, project: str = "REFERENCE") -> tuple[list[dict], str, int]:
    """The UNCLEAR_CRITERIA reasons for a release, one line on how much was rated, and how many
    criteria have no label yet (so "no reasons" isn't read as "all clear").

    One reason per requirement, naming its unclear criteria. INFO (D6): Doc 05 asks for ambiguity
    to be shown and clarified, and names no release impact, so a model's label never moves the
    decision. T1's rule for it is about tests: an unclear criterion is no test oracle.

    Every criterion on the requirement counts, whatever its status. An approved rewrite sits
    beside the original (W5-04 D3), so the original stays listed until its owner retires it."""
    criteria = in_scope(conn, release, project)
    labels = saved(conn, [c.input_hash for c in criteria])
    unclear: dict[str, list[tuple[Criterion, dict]]] = {}
    for c in criteria:
        label = labels.get(c.input_hash)
        if label and label["label"] != "TESTABLE":
            unclear.setdefault(c.requirement, []).append((c, label))
    reasons = []
    for requirement, found in unclear.items():
        total = sum(c.requirement == requirement for c in criteria)
        named = " ".join(f"{c.ac} ({label['label'].lower()}): {' '.join(label['reasons'])}" for c, label in found)
        reasons.append({"rule": "UNCLEAR_CRITERIA", "impact": "INFO", "requirement": requirement,
                        "priority": found[0][0].priority, "item": requirement,
                        "detail": f"{len(found)} of {total} criteria can't be tested as written. {named}",
                        "criteria": [f"{c.ac} {label['label'].lower()}" for c, label in found],
                        "evidence": [requirement, *(c.ac for c, _ in found)]})
    rated = sum(c.input_hash in labels for c in criteria)
    if not criteria:
        line = "Ambiguity: no acceptance criteria in scope to rate."
    elif not rated:
        line = f"Ambiguity: none of the {len(criteria)} criteria in scope has been rated yet."
    else:
        n = sum(len(f) for f in unclear.values())
        line = (f"Ambiguity: {n} of {rated} rated criteria can't be tested as written, on "
                f"{len(unclear)} requirement{'' if len(unclear) == 1 else 's'}. "
                "An AI model rated them; this doesn't affect the decision.")
        if rated < len(criteria):
            line += f" {len(criteria) - rated} more are not rated yet."
    return reasons, line, len(criteria) - rated


def save(engine: Engine, c: Criterion, label: str, reasons: list[str], call_id: int) -> None:
    with engine.begin() as conn:
        conn.execute(insert(AcLabel).values(input_hash=c.input_hash, prompt_version=PROMPT_VERSION,
                                            label=label, reasons=reasons, llm_call_id=call_id))


def label_missing(engine: Engine, criteria: list[Criterion], **llm_options) -> tuple[int, int, float]:
    """Rate each text that has no label yet, once. Returns (saved, failed, cost).
    A malformed reply or a refusal saves nothing, so that criterion stays "not rated"."""
    UsageBase.metadata.create_all(engine, checkfirst=True)

    def rate(c: Criterion) -> tuple[bool, float]:
        try:
            answer, call = classify_ac(c.ac_text, c.req_text, engine=engine, **llm_options)
        except (MalformedOutput, LLMRefusal) as e:
            return False, float(e.result.cost_usd or 0)
        save(engine, c, answer.label, answer.reasons, call.call_id)
        return True, float(call.cost_usd or 0)

    with ThreadPoolExecutor(WORKERS) as pool:
        done = list(pool.map(rate, criteria))
    ok = sum(d[0] for d in done)
    return ok, len(done) - ok, sum(d[1] for d in done)


def missing(conn: Connection, release: str | None, project: str) -> list[Criterion]:
    by_hash = {c.input_hash: c for c in in_scope(conn, release, project)}
    have = saved(conn, list(by_hash))
    return [c for h, c in by_hash.items() if h not in have]


def main() -> None:
    import argparse

    from delivery_assurance.db import get_engine

    ap = argparse.ArgumentParser(description="Rate how clear the acceptance criteria in scope are, and save it.")
    ap.add_argument("release", nargs="?", help="e.g. R26.10")
    ap.add_argument("--all", action="store_true", help="every release in the project")
    ap.add_argument("--project", default="REFERENCE")
    ap.add_argument("--dry-run", action="store_true", help="count and price them, call nothing")
    a = ap.parse_args()
    if a.all == bool(a.release):
        ap.error("give a release or --all")
    engine = get_engine()
    with engine.connect() as conn:
        if not in_scope(conn, a.release, a.project):
            ap.error(f"no criteria in scope for {a.release or 'any release'} in {a.project}")
        todo = missing(conn, a.release, a.project)
    print(f"{len(todo)} criteria to rate, one call each, on {model_for(TASK)}. "
          f"About ${len(todo) * EST_COST:.2f} at Sonnet 5.6 prices.")
    if a.dry_run or not todo:
        return
    ok, failed, cost = label_missing(engine, todo)
    print(f"Saved {ok}, failed {failed}, cost ${cost:.4f}")


if __name__ == "__main__":
    main()
