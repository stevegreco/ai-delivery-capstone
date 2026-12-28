"""W8-16: drafting in the background. Fake model: no network, no key, no cost. A run commits on
its own connections, so these tests write to DATABASE_URL and delete what they wrote."""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, func, insert, select, update

from delivery_assurance import drafting_runs as runs
from delivery_assurance.ac_candidate import AcCandidate
from delivery_assurance.ac_generation import run_one
from delivery_assurance.db import get_engine
from delivery_assurance.drafting_runs import DraftingRun, Refused, latest_run, read_run, runs_going, start
from delivery_assurance.grounded_output import GroundedOutput
from delivery_assurance.llm.usage import LlmCall
from delivery_assurance.test_candidate import TestCandidate
from delivery_assurance.test_generation import run_tests
from test_ac_generation import PACK, TARGET, TESTABLE, cand
from test_test_generation import make

AC, APPROVED_AC, DRAFT_AC = "AC-0044", "AC-0092", "AC-0066"
CALL = dict(provider="test", model="fake", prompt_version="t@v1", prompt_hash="0", input_tokens=1,
            output_tokens=1, cache_read_tokens=0, cache_write_tokens=0, latency_ms=1, cost_usd="0.002")


@pytest.fixture
def engine():
    """Deletes the runs a test started, with everything they made, after waiting for their threads."""
    engine = get_engine()
    with engine.begin() as conn:
        runs.ensure_table(conn)
        before = conn.execute(select(func.coalesce(func.max(DraftingRun.id), 0))).scalar_one()
    yield engine
    runs.wait_for_runs()
    with engine.begin() as conn:
        mine = DraftingRun.id > before
        calls = conn.execute(select(LlmCall.id).join(
            DraftingRun, DraftingRun.trace_id == LlmCall.trace_id).where(mine)).scalars().all()
        outputs = conn.execute(select(GroundedOutput.id).where(
            GroundedOutput.answer_call_id.in_(calls))).scalars().all()
        conn.execute(delete(DraftingRun).where(mine))
        for made in (AcCandidate, TestCandidate):
            conn.execute(delete(made).where(made.grounded_output_id.in_(outputs)))
        conn.execute(delete(GroundedOutput).where(GroundedOutput.id.in_(outputs)))
        conn.execute(delete(LlmCall).where(LlmCall.id.in_(calls)))


class Model:
    """Answers with the queued replies. An exception in the queue is raised; `gate` holds it back."""

    def __init__(self, *replies):
        self.queue, self.sent, self.gate, self.asked = list(replies), 0, Event(), Event()
        self.gate.set()
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **request):
        self.sent += 1
        self.asked.set()
        assert self.gate.wait(10)
        reply = self.queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(
            model="claude-haiku-5-5", stop_reason="end_turn", stop_details=None,
            content=[SimpleNamespace(type="text", text=json.dumps(reply))],
            usage=SimpleNamespace(input_tokens=800, output_tokens=200, cache_read_input_tokens=0,
                                  cache_creation_input_tokens=0), _request_id="req_test_drafting_runs")


@pytest.fixture
def model(monkeypatch):
    """The model behind both kinds of run, and the evidence pack of the generation tests."""
    model = Model()
    monkeypatch.setattr(runs, "build_target_pack", lambda conn, target: PACK)
    monkeypatch.setattr(runs, "run_one", lambda *a, **kw: run_one(*a, client=model, **kw))
    monkeypatch.setattr(runs, "run_tests", lambda *a, **kw: run_tests(*a, client=model, **kw))
    yield model
    model.gate.set()
    runs.wait_for_runs()     # before monkeypatch takes the fake away: a run still going would really pay


GOOD = {"candidates": [cand("the page is quick", [1]), cand("it answers within 2 seconds", [1])],
        "open_questions": ["How quick?"]}
SUPPORTED = {"verdicts": [{"claim": 1, "verdict": "SUPPORTED", "reason": "in [1]"}]}


def seen(engine, kind="ac", ac=AC) -> int:
    with engine.connect() as conn:
        return latest_run(conn, kind, ac)


def read(engine, run_id) -> dict:
    with engine.begin() as conn:
        return read_run(conn, run_id)


def ended(engine, run_id) -> dict:
    runs.wait_for_runs()
    return read(engine, run_id)


def states(view: dict) -> dict:
    return {s["key"]: s["state"] for s in view["steps"]}


def test_an_ac_run_reports_its_real_steps_and_leads_to_its_drafts(engine, model):
    model.queue = [GOOD, SUPPORTED, TESTABLE]
    started = start(engine, "ac", AC, seen=seen(engine), started_by=" Dana ")
    view = ended(engine, started.run_id)
    assert started.new and (view["state"], view["going"], view["error"]) == ("DONE", False, None)
    assert [(s["key"], s["state"], s["outcome"]) for s in view["steps"]] == [
        ("evidence", "DONE", "Found 2 sources"),
        ("write", "DONE", "Wrote 2 drafts and 1 open question"),
        ("check", "DONE", "1 of 2 drafts blocked by the rules"),
        ("judge", "DONE", "1 of 1 draft fully supported by the sources"),
        ("rate", "DONE", "1 of 1 draft rated clear and testable"),
        ("save", "DONE", "Saved 2 drafts")]
    times = [t for s in view["steps"] for t in (s["started_at"], s["finished_at"])]
    assert times == sorted(times)
    assert (view["ac"], view["started_by"], view["drafts"], view["current_step"]) == (AC, "Dana", 2, None)
    assert view["next"] == f"/review?type=ac&ac={AC}&drafted={view['output_id']}"
    assert view["cost_usd"] == pytest.approx(3 * (800 * 0.10 + 200 * 0.50) / 1e6)
    assert json.loads(json.dumps(view)) == view


def test_a_tests_run_keeps_its_focus_and_uses_the_real_evidence(engine, model):
    model.queue = [{"tests": [make()], "open_questions": []}, SUPPORTED]
    run_id = start(engine, "test", APPROVED_AC, seen=seen(engine, "test", APPROVED_AC),
                   focus="  duplicate   payment ").run_id
    view = ended(engine, run_id)
    assert list(states(view)) == ["evidence", "write", "check", "judge", "save"]
    assert view["state"] == "DONE" and view["focus"] == "duplicate payment" and view["started_by"] == "app"
    assert view["next"].startswith("/review?type=test&")


def test_a_step_is_shown_while_it_is_happening(engine, model):
    model.queue = [GOOD, SUPPORTED, TESTABLE]
    model.gate.clear()
    run_id = start(engine, "ac", AC, seen=seen(engine)).run_id
    assert model.asked.wait(10)
    view = read(engine, run_id)
    assert view["going"] and view["current_step"] == "write" and view["next"] is None
    assert list(states(view).values()) == ["DONE", "RUNNING", *["WAITING"] * 4]
    assert view["cost_usd"] == 0
    with engine.begin() as conn:
        assert run_id in [r["id"] for r in runs_going(conn)]
    model.gate.set()
    assert ended(engine, run_id)["state"] == "DONE"
    with engine.begin() as conn:
        assert run_id not in [r["id"] for r in runs_going(conn)]


def test_a_failing_call_says_which_step_failed_and_what_was_paid(engine, model):
    model.queue = [GOOD, ConnectionError("no network")]
    opened = seen(engine)
    view = ended(engine, start(engine, "ac", AC, seen=opened).run_id)
    assert view["state"] == "FAILED" and view["error"] == "ConnectionError: no network"
    assert states(view) == {"evidence": "DONE", "write": "DONE", "check": "DONE", "judge": "FAILED",
                            "rate": "NOT_RUN", "save": "NOT_RUN"}
    assert view["steps"][3]["outcome"] == "ConnectionError: no network"
    assert view["cost_usd"] > 0 and view["next"] == f"/draft/ac/{AC}"
    model.queue = [GOOD, SUPPORTED, TESTABLE]         # nothing was saved, so the page isn't out of date
    assert ended(engine, start(engine, "ac", AC, seen=opened).run_id)["state"] == "DONE"


def test_a_reply_that_cannot_be_used_is_a_failed_run_with_its_output(engine, model):
    model.queue = [{"candidates": "garbled"}]
    opened = seen(engine)
    view = ended(engine, start(engine, "ac", AC, seen=opened).run_id)
    assert view["state"] == "FAILED" and view["error"].startswith("MalformedOutput")
    assert states(view) == {"evidence": "DONE", "write": "FAILED", "check": "NOT_RUN", "judge": "NOT_RUN",
                            "rate": "NOT_RUN", "save": "DONE"}
    assert view["next"] == f"/draft/ac/{AC}"
    with pytest.raises(Refused):                      # it was paid for, so the old page is out of date
        start(engine, "ac", AC, seen=opened)


def test_a_failed_judge_does_not_lose_the_drafts(engine, model):
    model.queue = [GOOD, {"verdicts": "garbled"}, TESTABLE]
    view = ended(engine, start(engine, "ac", AC, seen=seen(engine)).run_id)
    assert (view["state"], view["drafts"], states(view)["judge"]) == ("DONE", 2, "FAILED")


def test_starting_twice_gives_one_run(engine, model):
    model.queue = [GOOD, SUPPORTED, TESTABLE]
    model.gate.clear()
    opened = seen(engine)
    with ThreadPoolExecutor(6) as pool:
        started = list(pool.map(lambda _: start(engine, "ac", AC, seen=opened), range(6)))
    assert len({s.run_id for s in started}) == 1 and sum(s.new for s in started) == 1
    model.gate.set()
    runs.wait_for_runs()
    assert model.sent == 3
    with pytest.raises(Refused, match="has had a new run"):       # and once it has ended
        start(engine, "ac", AC, seen=opened)
    assert model.sent == 3


def test_the_database_refuses_a_second_running_row(engine):
    row = dict(project="REFERENCE", kind="ac", source_ac=AC, started_by="test")
    with engine.connect() as conn:
        conn.execute(insert(DraftingRun).values(**row))
        with pytest.raises(Exception, match="uq_drafting_run_going"):
            conn.execute(insert(DraftingRun).values(**row))


def test_only_what_may_be_drafted_starts(engine, model):
    with pytest.raises(KeyError):
        start(engine, "ac", "AC-9999", seen=0)
    with pytest.raises(Refused, match="APPROVED ACs only"):
        start(engine, "test", DRAFT_AC, seen=0)
    with pytest.raises(Refused, match="has had a new run"):
        start(engine, "ac", AC, seen=None)
    with engine.begin() as conn:
        assert runs_going(conn) == [] and read_run(conn, 0) is None
    assert model.sent == 0


# A process that starts a run, waits until the run is inside its model call, and dies.
DIES = """
import os
from threading import Event
from delivery_assurance import drafting_runs as runs
from delivery_assurance.db import get_engine
from delivery_assurance.llm.usage import record
from test_ac_generation import PACK
from test_drafting_runs import AC, CALL
engine, paid = get_engine(), Event()
def run_one(target, pack, *, engine, progress):
    progress("write", "STARTED", None)
    with engine.begin() as conn:
        record(conn, **CALL)
    progress("write", "DONE", "Wrote 1 draft")
    progress("judge", "STARTED", None)
    paid.set()
    Event().wait()
runs.build_target_pack, runs.run_one = lambda conn, target: PACK, run_one
with engine.connect() as conn:
    opened = runs.latest_run(conn, "ac", AC)
started = runs.start(engine, "ac", AC, seen=opened)
assert paid.wait(10)
with engine.begin() as conn:
    print(started.run_id, runs.read_run(conn, started.run_id)["state"], flush=True)
os._exit(1)
"""


def test_a_run_whose_process_died_is_interrupted_and_a_person_can_start_again(engine, model):
    died = subprocess.run([sys.executable, "-c", DIES], cwd="tests", capture_output=True, text=True,
                          timeout=60)
    assert died.stdout, died.stderr
    run_id, state = died.stdout.split()
    assert state == "RUNNING"                          # its own process saw it alive
    view = read(engine, int(run_id))
    assert view["state"] == "INTERRUPTED" and "The app stopped" in view["error"]
    assert states(view)["judge"] == "INTERRUPTED" and states(view)["save"] == "NOT_RUN"
    assert view["cost_usd"] == 0.002 and view["next"] == f"/draft/ac/{AC}"
    assert model.sent == 0                             # reading it restarted nothing
    model.queue = [GOOD, SUPPORTED, TESTABLE]
    again = start(engine, "ac", AC, seen=seen(engine))
    assert again.new and ended(engine, again.run_id)["state"] == "DONE"
    assert read(engine, int(run_id))["state"] == "INTERRUPTED"


def test_a_run_that_died_after_saving_still_leads_to_its_drafts(engine, model):
    model.queue = [GOOD, SUPPORTED, TESTABLE]
    run_id = start(engine, "ac", AC, seen=seen(engine)).run_id
    runs.wait_for_runs()
    with engine.begin() as conn:                       # as if its last update was never written
        conn.execute(update(DraftingRun).where(DraftingRun.id == run_id)
                     .values(state="RUNNING", finished_at=None, output_id=None, cost_usd=None))
    view = read(engine, run_id)
    assert view["state"] == "INTERRUPTED" and "its 2 drafts had been saved" in view["error"]
    assert view["drafts"] == 2 and view["next"].startswith("/review?") and view["cost_usd"] > 0


def test_a_run_that_died_before_its_first_call_claims_no_older_call(engine):
    """Calls logged before W6-03 have no trace_id, and neither has this run."""
    with engine.connect() as conn:                     # rolled back
        for _ in range(2):
            call = conn.execute(insert(LlmCall).values(**CALL).returning(LlmCall.id)).scalar_one()
            conn.execute(insert(GroundedOutput).values(
                question="q", retrieval_method="hybrid", k=1, include_archived=False, chunk_ids=[],
                prompt_version="t@v1", answer_call_id=call, citation_problems=[], verdicts=[], status="OK"))
        run_id = conn.execute(insert(DraftingRun).values(
            project="REFERENCE", kind="ac", source_ac=AC, started_by="app").returning(DraftingRun.id)).scalar_one()
        view = read_run(conn, run_id)
    assert (view["state"], view["output_id"], view["cost_usd"]) == ("INTERRUPTED", None, 0)


def test_a_missed_progress_update_does_not_end_a_paid_run(engine, model, monkeypatch):
    model.queue = [GOOD, SUPPORTED, TESTABLE]
    log = runs.StepLog.__call__

    def flaky(self, step, state, outcome=None):
        real, self.engine = self.engine, SimpleNamespace(begin=lambda: 1 / 0) if step == "judge" else self.engine
        log(self, step, state, outcome)
        self.engine = real
    monkeypatch.setattr(runs.StepLog, "__call__", flaky)
    view = ended(engine, start(engine, "ac", AC, seen=seen(engine)).run_id)
    assert view["state"] == "DONE" and set(states(view).values()) == {"DONE"}


def test_generation_is_the_same_with_and_without_a_callback(engine):
    """Same requests, same result, same rows."""
    def once(**options):
        model, sent = Model(GOOD, SUPPORTED, TESTABLE), []
        create = model.messages.create
        model.messages.create = lambda **request: sent.append(request) or create(**request)
        run = run_one(TARGET, PACK, client=model, engine=engine, **options)
        with engine.begin() as conn:
            rows = [{k: v for k, v in r.items() if k not in ("id", "created_at", "grounded_output_id",
                                                             "classifier_call_id")}
                    for r in conn.execute(select(AcCandidate).where(
                        AcCandidate.grounded_output_id == run.output_id)
                        .order_by(AcCandidate.position).with_only_columns(*AcCandidate.__table__.c)).mappings()]
            conn.execute(delete(AcCandidate).where(AcCandidate.grounded_output_id == run.output_id))
            conn.execute(delete(GroundedOutput).where(GroundedOutput.id == run.output_id))
            conn.execute(delete(LlmCall).where(LlmCall.id.in_([c.call_id for c in run.calls])))
        return sent, rows, run.error
    heard = []
    plain, watched = once(), once(progress=lambda *event: heard.append(event[:2]))
    assert plain == watched and len(plain[1]) == 2
    assert heard == [(step, state) for step in ("write", "check", "judge", "rate", "save")
                     for state in ("STARTED", "DONE")]


def test_steps_that_do_not_happen_are_not_reported(engine, model):
    model.queue = [{"candidates": [cand("it answers within 2 seconds", [1])], "open_questions": []}]
    view = ended(engine, start(engine, "ac", AC, seen=seen(engine)).run_id)
    assert view["state"] == "DONE" and model.sent == 1
    assert (states(view)["judge"], states(view)["rate"], states(view)["save"]) == ("NOT_RUN", "NOT_RUN", "DONE")
