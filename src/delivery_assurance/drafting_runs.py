"""Drafting in the background (W8-16): table drafting_run, and the thread that does the work.

    started = start(engine, "ac", "AC-0044", seen=latest_run(conn, "ac", "AC-0044"))
    with engine.begin() as conn:
        view = read_run(conn, started.run_id)

The page that starts a run doesn't wait for it. The run's row says what is happening, so any page
can show it and closing the tab loses nothing.

  - One run at a time per project, criterion and kind: a partial unique index. A second start
    gets the run that is already going and pays nothing.
  - A run is alive while its process holds a Postgres advisory lock on its ID, on a connection of
    its own. If the process dies, however it dies, Postgres drops the lock. The next read finds a
    RUNNING row nobody holds and marks it INTERRUPTED. Nothing is ever restarted by itself.
  - Every model call of a run shares one trace_id, so what was paid is known even when the run
    didn't get to its end.

  - A person can stop a run (W8-17). It ends before its next paid step, not in the middle of one:
    a call that was sent is paid for either way.

Only the app uses this. The command line calls run_one and run_tests directly.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from threading import Thread
from threading import enumerate as live_threads
from urllib.parse import urlencode

from sqlalchemy import (CheckConstraint, Connection, DateTime, Engine, ForeignKey, Index, Numeric, Text,
                        func, inspect, select, text, update)
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.ac_candidate import AcCandidate
from delivery_assurance.ac_generation import (Generation, Target, build_target_pack, counted, load_target,
                                             reason, run_one)
from delivery_assurance.grounded_output import GroundedOutput
from delivery_assurance.llm.usage import LlmCall, UsageBase, trace
from delivery_assurance.test_candidate import TestCandidate
from delivery_assurance.test_evidence import build_test_pack, load_test_target
from delivery_assurance.test_generation import TestRun, run_tests

log = logging.getLogger(__name__)

# RUNNING; DONE: drafts were saved; FAILED: it ended without drafts; INTERRUPTED: its process died.
STATES = ("RUNNING", "DONE", "FAILED", "INTERRUPTED")
LOCK = 816                      # first half of the advisory lock's key; the run's ID is the second
THREAD = "drafting-run-"
PAID = frozenset({"write", "judge", "rate"})     # the steps that call a model
CANDIDATES = {"ac": AcCandidate, "test": TestCandidate}
WORKFLOWS = {"ac": "ac-generation", "test": "test-generation"}   # as run_one and run_tests name theirs

# The steps a run can go through, in order. evidence happens here, the rest in run_one or run_tests.
STEPS = {
    "ac": {"evidence": "Read the sources", "write": "Write the criteria", "check": "Check the rules",
           "judge": "Check the facts", "rate": "Rate how testable they are", "save": "Save the drafts"},
    "test": {"evidence": "Read the sources", "write": "Write the tests", "check": "Check the rules",
             "judge": "Check the facts", "save": "Save the drafts"},
}


# On UsageBase, like the other records of what people and models did: rebuild-db never drops it.
class DraftingRun(UsageBase):
    __tablename__ = "drafting_run"
    __table_args__ = (
        CheckConstraint("kind IN ('ac', 'test')", name="kind"),
        CheckConstraint(f"state IN {STATES}", name="state"),
        Index("uq_drafting_run_going", "project", "kind", "source_ac", unique=True,
              postgresql_where=text("state = 'RUNNING'")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    project: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    source_ac: Mapped[str] = mapped_column(Text)          # external ID, so a data reload keeps it
    focus: Mapped[str | None] = mapped_column(Text)       # tests only: what to test
    started_by: Mapped[str] = mapped_column(Text)         # the name typed in the app, or "app"
    state: Mapped[str] = mapped_column(Text, server_default="RUNNING")
    current_step: Mapped[str | None] = mapped_column(Text)
    # [{step, state, started_at, finished_at, outcome}], only the steps that really started
    steps: Mapped[list] = mapped_column(JSONB, server_default="[]")
    error: Mapped[str | None] = mapped_column(Text)
    output_id: Mapped[int | None] = mapped_column(ForeignKey("grounded_output.id"))
    trace_id: Mapped[str | None] = mapped_column(Text)    # its llm_call rows
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))  # when it ended; NULL: no price known


class DraftingStop(UsageBase):
    """A person asked a run to stop. A table of its own, because drafting_run already exists in
    databases that no migration reaches."""
    __tablename__ = "drafting_stop"
    run_id: Mapped[int] = mapped_column(ForeignKey("drafting_run.id", ondelete="CASCADE"), primary_key=True)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    asked_by: Mapped[str] = mapped_column(Text)


def ensure_table(conn: Connection) -> None:
    if not all(inspect(conn).has_table(t.__tablename__) for t in (DraftingRun, DraftingStop)):
        UsageBase.metadata.create_all(conn, checkfirst=True)


class Refused(Exception):
    """Nothing was run and nothing was paid. The message is for the page."""


STOPPED = "It ended before the next paid step, so no drafts were saved. Any call it had already made is paid for."


class Stopped(Exception):
    """A person asked the run to stop, and its next step would have been paid."""


@dataclass(frozen=True)
class Started:
    run_id: int
    new: bool    # False: this is the run that was already going


# --- Starting ------------------------------------------------------------------

def latest_run(conn: Connection, kind: str, ac: str, project: str = "REFERENCE") -> int:
    """The output of the criterion's latest run, 0 if none: what a page has `seen`. Counts runs
    from the command line that wrote drafts, and the app's runs that paid but wrote none."""
    ensure_table(conn)
    made, run = CANDIDATES[kind], DraftingRun
    return max(
        conn.execute(select(func.coalesce(func.max(made.grounded_output_id), 0)).where(
            made.project == project, made.source_ac == ac, made.status != "EVAL")).scalar_one(),
        conn.execute(select(func.coalesce(func.max(run.output_id), 0)).where(
            run.project == project, run.source_ac == ac, run.kind == kind)).scalar_one())


def start(engine: Engine, kind: str, ac: str, *, seen: int | str | None, focus: str = "",
          started_by: str = "", project: str = "REFERENCE") -> Started:
    """Start a paid run on a thread and return at once, or return the one already going.

    seen: latest_run() when the page was drawn. Raises KeyError for an unknown criterion, and
    Refused when the criterion can't be drafted from or the page is out of date.
    """
    conn, handed_over = engine.connect(), False
    try:
        ensure_table(conn)
        try:
            target, domain = (load_test_target(conn, ac, project) if kind == "test"
                              else (load_target(conn, ac, project), None))
        except ValueError as e:          # the rule lives in load_test_target: APPROVED ACs only
            raise Refused(str(e)) from e
        focus_text = (" ".join(focus.split()) or None) if kind == "test" else None
        end_dead_runs(conn)
        run_id = conn.execute(
            insert(DraftingRun).values(project=project, kind=kind, source_ac=ac, focus=focus_text,
                                       started_by=" ".join(started_by.split()) or "app")
            .on_conflict_do_nothing(index_elements=["project", "kind", "source_ac"],
                                    index_where=text("state = 'RUNNING'"))
            .returning(DraftingRun.id)).scalar_one_or_none()
        if run_id is None:
            run_id = conn.execute(select(func.max(DraftingRun.id)).where(
                DraftingRun.project == project, DraftingRun.kind == kind,
                DraftingRun.source_ac == ac)).scalar_one()
            conn.commit()
            return Started(run_id, new=False)
        # Only now that no other run can be going: one that ended a moment ago has saved its drafts.
        if str(seen) != str(latest_run(conn, kind, ac, project)):
            raise Refused(f"{ac} has had a new run since you opened this page, so nothing was run. "
                          "This page now shows the latest state.")
        # Taken before the commit, so nobody ever sees the row without its lock. It belongs to the
        # connection, not the transaction, and the thread keeps the connection until the run ends.
        conn.execute(text("SELECT pg_advisory_lock(:lock, :id)"), {"lock": LOCK, "id": run_id})
        conn.commit()
        # daemon: stopping the server stops the run, instead of the run holding up the server.
        Thread(target=work, name=f"{THREAD}{run_id}", daemon=True,
               args=(engine, conn, run_id, kind, target, domain, focus_text)).start()
        handed_over = True
        return Started(run_id, new=True)
    finally:
        if not handed_over:
            let_go(conn)


def ask_to_stop(conn: Connection, run_id: int, asked_by: str = "") -> None:
    """Ask a run that is going to stop before its next paid step. Asking twice, or asking a run that
    has ended, changes nothing."""
    ensure_table(conn)
    going = conn.execute(select(DraftingRun.id).where(DraftingRun.id == run_id, DraftingRun.state == "RUNNING")
                         .with_for_update()).scalar_one_or_none()
    if going:
        conn.execute(insert(DraftingStop).values(run_id=run_id, asked_by=" ".join(asked_by.split()) or "app")
                     .on_conflict_do_nothing())


def let_go(lock: Connection) -> None:
    """Really disconnect, whatever the engine's pool does: that is what releases the lock."""
    try:
        lock.invalidate()
    finally:
        lock.close()


def wait_for_runs(timeout: float = 10) -> None:
    """Wait for this process's runs. For tests: a run must not outlive the test that started it."""
    for thread in live_threads():
        if thread.name.startswith(THREAD):
            thread.join(timeout)
            if thread.is_alive():
                raise TimeoutError(f"{thread.name} is still going")


# --- The work, on its own thread -----------------------------------------------

class StepLog:
    """Writes each step to the run's row as it happens. This is run_one's `progress`."""

    def __init__(self, engine: Engine, run_id: int):
        self.engine, self.run_id = engine, run_id
        self.steps: list[dict] = []

    def __call__(self, step: str, state: str, outcome: str | None = None) -> None:
        if state == "STARTED" and step in PAID and self.asked_to_stop():
            raise Stopped
        if state == "STARTED":
            self.steps.append({"step": step, "state": "RUNNING", "started_at": now(),
                               "finished_at": None, "outcome": None})
        else:
            self.steps[-1] |= {"state": state, "finished_at": now(), "outcome": outcome}
        try:
            with self.engine.begin() as conn:
                conn.execute(update(DraftingRun).where(DraftingRun.id == self.run_id)
                             .values(steps=self.steps, current_step=self.current))
        except Exception:      # a missed update must not end a run that is being paid for
            log.exception("drafting run %s: step %s not written", self.run_id, step)

    def asked_to_stop(self) -> bool:
        try:
            with self.engine.connect() as conn:
                return conn.execute(select(DraftingStop.run_id)
                                    .where(DraftingStop.run_id == self.run_id)).first() is not None
        except Exception:      # not knowing must not end a run that is being paid for
            log.exception("drafting run %s: couldn't check for a stop", self.run_id)
            return False

    @property
    def current(self) -> str | None:
        return self.steps[-1]["step"] if self.steps and self.steps[-1]["state"] == "RUNNING" else None


def work(engine: Engine, lock: Connection, run_id: int, kind: str, target: Target, domain: str | None,
         focus: str | None) -> None:
    steps = StepLog(engine, run_id)
    try:
        try:
            with trace(WORKFLOWS[kind]) as trace_id:     # run_one and run_tests join it
                with engine.begin() as conn:
                    conn.execute(update(DraftingRun).where(DraftingRun.id == run_id)
                                 .values(trace_id=trace_id))
                result = draft(engine, kind, target, domain, focus, steps)
            state, error = ("DONE", None) if result.draft else ("FAILED", result.error)
            output_id = result.output_id
        except Stopped:
            state, output_id = "FAILED", None
            error = STOPPED
        except Exception as e:       # no key, no network, rate limit: only the adapter knows the types
            log.exception("drafting run %s failed", run_id)
            if steps.current:
                steps(steps.current, "FAILED", reason(e))
            state, error, output_id = "FAILED", f"{type(e).__name__}: {e}", None
        with engine.begin() as conn:
            # Not only WHERE state = 'RUNNING': a run that lost its lock connection was marked
            # INTERRUPTED, but if it got here it did end, and this is how.
            finish(conn, run_id, state=state, error=error, output_id=output_id, steps=steps.steps)
    except Exception:                # the database is gone; the next read finds the run dead
        log.exception("drafting run %s: its end was not written", run_id)
    finally:
        let_go(lock)


def draft(engine: Engine, kind: str, target: Target, domain: str | None, focus: str | None,
          steps: StepLog) -> Generation | TestRun:
    """The same work as `uv run gen-ac` and `uv run gen-tests`. It records its own calls and drafts."""
    steps("evidence", "STARTED")
    with engine.connect() as conn:       # closed before the slow part
        pack = (build_test_pack(conn, target, domain, focus=focus) if kind == "test"
                else build_target_pack(conn, target))
    steps("evidence", "DONE", f"Found {counted(len(pack.hits), 'source')}")
    if kind == "test":
        return run_tests(target, pack, focus=focus, engine=engine, progress=steps)
    return run_one(target, pack, engine=engine, progress=steps)


# --- Ending --------------------------------------------------------------------

def now() -> str:
    return datetime.now(UTC).isoformat()


def cost_so_far(conn: Connection, trace_id: str | None) -> Decimal | None:
    """What the run's recorded calls cost. None: there are calls, but no price is known for them."""
    if trace_id is None:         # it ended before its first call; old calls have no trace_id either
        return Decimal(0)
    calls, cost = conn.execute(select(func.count(), func.sum(LlmCall.cost_usd))
                               .where(LlmCall.trace_id == trace_id)).one()
    return cost if calls else Decimal(0)


def finish(conn: Connection, run_id: int, **fields) -> None:
    run = DraftingRun
    trace_id = conn.execute(select(run.trace_id).where(run.id == run_id)).scalar_one()
    conn.execute(update(run).where(run.id == run_id).values(
        finished_at=func.clock_timestamp(), current_step=None, cost_usd=cost_so_far(conn, trace_id), **fields))


def end_dead_runs(conn: Connection) -> None:
    """Mark as INTERRUPTED every RUNNING run whose lock nobody holds."""
    run = DraftingRun
    for run_id in conn.execute(select(run.id).where(run.state == "RUNNING").order_by(run.id)).scalars().all():
        if not conn.execute(text("SELECT pg_try_advisory_xact_lock(:lock, :id)"),
                            {"lock": LOCK, "id": run_id}).scalar_one():
            continue
        # Read again now that we hold the lock: it may have ended normally in between.
        row = conn.execute(select(run).where(run.id == run_id, run.state == "RUNNING")
                           .with_for_update()).mappings().one_or_none()
        if row is None:
            continue
        # It may have died after saving its drafts and before saying so.
        output_id = row["trace_id"] and conn.execute(select(GroundedOutput.id).join(
            LlmCall, LlmCall.id == GroundedOutput.answer_call_id).where(
            LlmCall.trace_id == row["trace_id"])).scalar_one_or_none()
        saved = drafts_of(conn, row["kind"], output_id)
        steps = [s | {"state": "INTERRUPTED"} if s["state"] == "RUNNING" else s for s in row["steps"]]
        finish(conn, run_id, state="INTERRUPTED", steps=steps, output_id=output_id, error=(
            f"The app stopped before this run ended, but its {counted(saved, 'draft')} had been saved."
            if saved else
            "The app stopped before this run ended, so there are no drafts. It won't start again by "
            "itself. Any model call that had finished is on record."))


# --- Reading -------------------------------------------------------------------

def drafts_of(conn: Connection, kind: str, output_id: int | None) -> int:
    made = CANDIDATES[kind]
    return conn.execute(select(func.count()).select_from(made)
                        .where(made.grounded_output_id == output_id)).scalar_one()


def read_run(conn: Connection, run_id: int) -> dict | None:
    """One run as a page or a poll shows it: plain values, ready for JSON. None if unknown.
    Give it a connection that commits (`with begin() as conn`): it may find that a run died."""
    ensure_table(conn)
    end_dead_runs(conn)
    row = conn.execute(select(DraftingRun).where(DraftingRun.id == run_id)).mappings().one_or_none()
    return view(conn, row) if row else None


def runs_going(conn: Connection, project: str = "REFERENCE") -> list[dict]:
    """Every run still going, oldest first, each like read_run's. It also needs to commit."""
    ensure_table(conn)
    end_dead_runs(conn)
    rows = conn.execute(select(DraftingRun).where(
        DraftingRun.project == project, DraftingRun.state == "RUNNING").order_by(DraftingRun.id)).mappings().all()
    return [view(conn, r) for r in rows]


def view(conn: Connection, row) -> dict:
    going, kind, output_id = row["state"] == "RUNNING", row["kind"], row["output_id"]
    drafts = drafts_of(conn, kind, output_id)
    cost = cost_so_far(conn, row["trace_id"]) if going else row["cost_usd"]
    happened = {s["step"]: s for s in row["steps"]}
    stop = conn.execute(select(DraftingStop.asked_by).where(DraftingStop.run_id == row["id"])).scalar_one_or_none()
    steps = []
    for key, title in STEPS[kind].items():
        s = happened.get(key) or {"state": "WAITING" if going else "NOT_RUN", "outcome": None,
                                  "started_at": None, "finished_at": None}
        steps.append({"key": key, "title": title, "state": s["state"], "outcome": s["outcome"],
                      "started_at": s["started_at"], "finished_at": s["finished_at"],
                      "seconds": seconds(s["started_at"], s["finished_at"], going)})
    ahead = any(s["state"] == "WAITING" and s["key"] in PAID for s in steps)
    started, finished = row["started_at"].isoformat(), row["finished_at"] and row["finished_at"].isoformat()
    return {"id": row["id"], "kind": kind, "ac": row["source_ac"], "project": row["project"],
            "focus": row["focus"], "started_by": row["started_by"], "state": row["state"], "going": going,
            "can_stop": going and ahead and stop is None, "stopping": going and ahead and stop is not None,
            "stop_too_late": going and not ahead and stop is not None,
            "stopped_by": stop if row["error"] == STOPPED else None,
            "current_step": row["current_step"], "steps": steps, "error": row["error"],
            "output_id": output_id, "drafts": drafts, "cost_usd": None if cost is None else float(cost),
            "started_at": started, "finished_at": finished, "seconds": seconds(started, finished, going),
            "next": None if going else next_page(row, drafts)}


def seconds(started: str | None, finished: str | None, going: bool) -> float | None:
    """How long it took, or has taken so far. None: not started, or it never got to an end."""
    if not started or not (finished or going):
        return None
    end = datetime.fromisoformat(finished) if finished else datetime.now(UTC)
    return round((end - datetime.fromisoformat(started)).total_seconds(), 1)


def next_page(row, drafts: int) -> str:
    """The drafts in the review queue, or the free preview, where a person can start a new run."""
    kind, ac = row["kind"], row["source_ac"]
    if drafts:
        return f"/review?{urlencode({'type': kind, 'ac': ac, 'drafted': row['output_id']})}"
    return f"/draft/{kind}/{ac}" + (f"?{urlencode({'focus': row['focus']})}" if row["focus"] else "")
