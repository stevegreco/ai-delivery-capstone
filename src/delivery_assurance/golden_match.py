"""Checking the golden scorer's LLM matches (W8-05, D2, D3 and D6; docs/review-process.md part B).

    golden_match    what the LLM said: one row per expected item per scoring run. Written by
                    golden-eval, never changed. test_candidate_id NULL means "no test covers it".
    golden_verdict  what a person said about one match. Append-only; the newest one counts.
        AGREE     the match is right (for a missing item: yes, it really is missing)
        REASSIGN  another test from the same run covers the item: test_candidate_id
        DISPUTE   the matched test doesn't cover it, and neither does any other

The corrected result is computed from both and shown beside the LLM's. Nothing overwrites
the original (D3). Both tables are on UsageBase, so rebuild-db never drops them.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import (ARRAY, CheckConstraint, Connection, DateTime, ForeignKey, Index, Integer,
                        RowMapping, Text, UniqueConstraint, func, insert, text)
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.llm.usage import UsageBase
from delivery_assurance.review import ReviewError
from delivery_assurance.test_candidate import TestCandidate  # noqa: F401  (FK target)

VERDICTS = ("AGREE", "REASSIGN", "DISPUTE")


class GoldenMatch(UsageBase):
    __tablename__ = "golden_match"
    __table_args__ = (UniqueConstraint("match_call_id", "item_no", name="uq_golden_match_item"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    golden: Mapped[str] = mapped_column(Text)             # G-005
    match_call_id: Mapped[int] = mapped_column(ForeignKey("llm_call.id"))  # names the run
    item_no: Mapped[int]                                  # 1..n in the expected answer
    item: Mapped[str] = mapped_column(Text)
    test_candidate_id: Mapped[int | None] = mapped_column(ForeignKey("test_candidate.id"))
    reason: Mapped[str | None] = mapped_column(Text)      # the LLM's; NULL: not kept (before W8-05)
    # Facts about the run, the same on each of its rows: which tests the LLM chose from
    # (BLOCKED ones are never offered), and whether all of them verify an approved AC.
    test_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    all_linked: Mapped[bool]


class GoldenVerdict(UsageBase):
    __tablename__ = "golden_verdict"
    __table_args__ = (
        CheckConstraint("verdict IN ('AGREE', 'REASSIGN', 'DISPUTE')", name="verdict"),
        CheckConstraint("(verdict = 'REASSIGN') = (test_candidate_id IS NOT NULL)",
                        name="reassign_names_a_test"),
        CheckConstraint("btrim(reason) <> '' AND btrim(reviewer) <> ''", name="who_and_why"),
        Index("ix_golden_verdict_match", "golden_match_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    golden_match_id: Mapped[int] = mapped_column(ForeignKey("golden_match.id"))
    verdict: Mapped[str] = mapped_column(Text)
    test_candidate_id: Mapped[int | None] = mapped_column(ForeignKey("test_candidate.id"))
    reason: Mapped[str] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(Text)


def ensure_golden_tables(conn: Connection) -> None:
    UsageBase.metadata.create_all(conn, checkfirst=True)


def decide(tests: Sequence[int | str | None], all_linked: bool) -> str:
    """The golden's decision state, from the test found for each item (None: missing)."""
    return "TEST_DRAFT" if all_linked and all(tests) else "TEST_DRAFT_INCOMPLETE"


def save_matches(conn: Connection, golden: str, call_id: int,
                 items: Sequence[tuple[str, int | None, str | None]], test_ids: list[int],
                 all_linked: bool, **fields) -> None:
    """items: (item, matched test or None, the LLM's reason), in the golden's order."""
    ensure_golden_tables(conn)
    conn.execute(insert(GoldenMatch), [
        dict(golden=golden, match_call_id=call_id, item_no=n, item=item, test_candidate_id=test,
             reason=reason, test_ids=test_ids, all_linked=all_linked, **fields)
        for n, (item, test, reason) in enumerate(items, start=1)])


# --- Reading a run back ----------------------------------------------------------

@dataclass
class Item:
    """One expected item: the LLM's match and the verdicts on it, newest first."""
    match: RowMapping
    verdicts: list[RowMapping] = field(default_factory=list)

    @property
    def test(self) -> int | None:
        """The test that covers this item, as far as anyone knows now."""
        latest = self.verdicts[0] if self.verdicts else None
        if latest is None or latest["verdict"] == "AGREE":
            return self.match["test_candidate_id"]
        return latest["test_candidate_id"]      # NULL for DISPUTE


@dataclass
class Run:
    """One scoring run of one golden."""
    call_id: int
    golden: str
    scored_at: datetime
    test_ids: list[int]
    all_linked: bool
    items: list[Item]

    @property
    def checked(self) -> int:
        return sum(bool(i.verdicts) for i in self.items)

    @property
    def original(self) -> str:
        return decide([i.match["test_candidate_id"] for i in self.items], self.all_linked)

    @property
    def corrected(self) -> str:
        """Items nobody has checked keep the LLM's match, so read this with `checked`."""
        return decide([i.test for i in self.items], self.all_linked)


def load_runs(conn: Connection, call_id: int | None = None) -> list[Run]:
    """Every scoring run, newest first; or only the one."""
    ensure_golden_tables(conn)
    runs: dict[int, Run] = {}
    items: dict[int, Item] = {}
    for m in conn.execute(text("""
            SELECT * FROM golden_match WHERE CAST(:c AS integer) IS NULL OR match_call_id = :c
            ORDER BY match_call_id DESC, item_no"""), {"c": call_id}).mappings():
        run = runs.setdefault(m["match_call_id"], Run(m["match_call_id"], m["golden"], m["created_at"],
                                                      m["test_ids"], m["all_linked"], []))
        items[m["id"]] = Item(m)
        run.items.append(items[m["id"]])
    for v in conn.execute(text("SELECT * FROM golden_verdict WHERE golden_match_id = ANY(:ids) "
                               "ORDER BY id DESC"), {"ids": list(items)}).mappings():
        items[v["golden_match_id"]].verdicts.append(v)
    return list(runs.values())


# --- Recording a verdict -----------------------------------------------------------

def give_verdict(conn: Connection, match_id: int, verdict: str, reviewer: str, reason: str,
                 test: int | None = None) -> int:
    """Record one verdict, or raise ReviewError and write nothing."""
    m = conn.execute(text("SELECT * FROM golden_match WHERE id = :id"),
                     {"id": match_id}).mappings().one_or_none()
    if m is None:
        raise ReviewError(f"golden match {match_id} not found")
    if verdict not in VERDICTS:
        raise ReviewError("choose agree, reassign or dispute")
    if not (reason or "").strip():
        raise ReviewError("a verdict needs a reason, even when you agree")
    if verdict == "REASSIGN":
        if test is None:
            raise ReviewError("choose the test that does cover the item")
        if test not in m["test_ids"]:
            raise ReviewError(f"T{test} was not part of this scoring run")
        if test == m["test_candidate_id"]:
            raise ReviewError(f"T{test} is already the match: agree with it instead")
    elif test is not None:
        raise ReviewError("a test is only named when you reassign")
    if verdict == "DISPUTE" and m["test_candidate_id"] is None:
        raise ReviewError("the item is already marked missing: agree, or reassign it to a test")
    return conn.execute(insert(GoldenVerdict).values(
        golden_match_id=match_id, verdict=verdict, test_candidate_id=test, reason=reason.strip(),
        reviewer=reviewer).returning(GoldenVerdict.id)).scalar_one()
