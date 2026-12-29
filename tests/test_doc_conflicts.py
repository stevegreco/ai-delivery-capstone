"""W8-23: conflicts between current documents. A fake model, no paid calls."""

import json
import re
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from delivery_assurance import doc_conflicts as dc
from delivery_assurance.db import get_engine
from delivery_assurance.web import conflicts as web
from delivery_assurance.web.core import db


def passage(chunk, body, kind="prose"):
    doc = chunk.partition("§")[0]
    return dc.Passage(chunk, doc, "Title", kind, body, f"{doc} v1.0 [{chunk}]")


def statement(chunk, body):
    return dc.Statement(body, (passage(chunk, body),))


def answer(n, verdict="CONFLICT", a="", b="", question="Which one applies?"):
    return {"pair": n, "verdict": verdict, "reason": "They differ.", "quote_a": a, "quote_b": b,
            "question": question if verdict == "CONFLICT" else ""}


@pytest.fixture
def conn():
    with get_engine().connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()


@pytest.fixture
def model(monkeypatch):
    """Replaces the paid call. model(reply) sets what it answers: a function of the input."""
    sent = []

    def use(reply):
        def fake(version, instructions, user_input, **options):
            sent.append(user_input)
            body = reply(user_input)
            return SimpleNamespace(text=body if isinstance(body, str) else json.dumps({"items": body}),
                                   model="fake", call_id=len(sent), input_tokens=100, output_tokens=50,
                                   cache_read_tokens=0, cache_write_tokens=0, cost_usd=dc.Decimal("0.001"))
        monkeypatch.setattr(dc, "complete", fake)
        return sent
    return use


@pytest.fixture
def files(monkeypatch, tmp_path):
    monkeypatch.setattr(dc, "RESULTS", tmp_path / "results.json")
    monkeypatch.setattr(dc, "REPORT", tmp_path / "report.md")
    monkeypatch.setattr(dc, "ROOT", tmp_path)
    return tmp_path


@pytest.fixture
def get(conn, files):
    """The page on a small app of its own, so the test doesn't depend on web/app.py."""
    app = FastAPI()
    app.include_router(web.router)
    app.dependency_overrides[db] = lambda: conn
    return lambda: TestClient(app).get("/conflicts")


# --- Statements and pairs --------------------------------------------------------------

def test_only_current_documents_are_read(conn):
    found = dc.load_passages(conn)
    assert {p.document_id for p in found} == {f"DOC-0{n}" for n in range(1, 8)}
    assert all(p.chunk_id in p.citation and " v" in p.citation for p in found)


def test_prose_becomes_sentences_and_a_table_row_stays_whole():
    assert dc.split(passage("D1§1", "Limit is 99.95%. It\napplies daily.\n\nNew block")) == [
        "Limit is 99.95%.", "It applies daily.", "New block"]
    assert dc.split(passage("D1-T1", "Risk: One. Two; Impact: X\nRisk: B", "table")) == [
        "Risk: One. Two; Impact: X", "Risk: B"]


def test_text_most_documents_repeat_is_dropped_and_a_copy_is_kept_once():
    pages = [passage(f"D{n}§1", f"Read the whole manual. Rule number {n}.") for n in range(1, 5)]
    pages.append(passage("D4§2", "Rule number 1."))
    kept, dropped = dc.statements(pages)
    assert dropped == ["Read the whole manual."]
    assert [s.text for s in kept] == [f"Rule number {n}." for n in range(1, 5)]
    assert [p.chunk_id for p in kept[0].places] == ["D1§1", "D4§2"]


def test_pairs_are_close_bounded_and_never_from_one_passage():
    same = passage("D1§1", "one. two.")
    found = [dc.Statement("one", (same,)), dc.Statement("two", (same,)),
             statement("D2§1", "three"), statement("D3§1", "far")]
    vectors = {"one": [1.0, 0.0], "two": [1.0, 0.0], "three": [0.8, 0.6], "far": [0.0, 1.0]}

    def pairs(**bounds):
        return [(p.a.text, p.b.text) for p in dc.make_pairs(found, lambda texts: [vectors[t] for t in texts], **bounds)]
    assert pairs(top_k=5, min_similarity=0.7) == [("one", "three"), ("two", "three")]
    assert ("three", "far") in pairs(top_k=5, min_similarity=0.5)
    assert len(pairs(top_k=1, min_similarity=0.0)) <= len(found)
    assert dc.make_pairs([]) == []


# --- Answers and checks ----------------------------------------------------------------

PAIR = dc.Pair("R1", statement("D1§1", "Refunds take 14 days."), statement("D2§1", "Refunds take 30 days."), 0.9)


def test_quotes_must_be_in_their_own_passage(model):
    def item(a, b):
        model(lambda _: [answer(1, a=a, b=b)])
        return dc.compare([PAIR], model="fake")["items"][0]
    good = item("14  days", "30 days")
    assert (good["status"], good["problems"]) == ("SUPPORTED", [])
    assert "[D1§1]" in good["a"]["citation"] and "[D2§1]" in good["b"]["citation"]
    swapped = item("30 days", "14 days")
    assert swapped["status"] == "UNSUPPORTED" and len(swapped["problems"]) == 2
    assert swapped["verdict"] == "CONFLICT"                           # kept, not dropped
    assert item("", "30 days")["problems"] == ["No quote from the first passage."]


def test_two_sides_from_one_passage_are_not_supported():
    pair = dc.Pair("R1", PAIR.a, PAIR.a, 1.0)
    c = dc.Comparison(**answer(1, a="14 days", b="14 days"))
    assert dc.check(pair, c) == ["Both sides come from the same passage."]


def test_missing_and_unreadable_answers_are_kept(model):
    model(lambda _: [answer(2, "UNRELATED", "14 days", "30 days"), answer(9)])
    run = dc.compare([PAIR, PAIR], model="fake")
    assert [i["status"] for i in run["items"]] == ["NO_ANSWER", "SUPPORTED"]
    model(lambda _: "not json")
    run = dc.compare([PAIR], model="fake")
    assert run["items"][0]["status"] == "NO_ANSWER" and run["cost_usd"] == 0.001


def test_pairs_go_in_batches_and_the_cost_is_added_up(model):
    sent = model(lambda text: [answer(n, "UNRELATED", "14 days", "30 days")
                               for n in range(1, text.count("### Pair") + 1)])
    run = dc.compare([PAIR] * (dc.BATCH + 1), model="fake")
    assert len(sent) == run["calls"] == 2 and run["pairs"] == len(run["items"]) == dc.BATCH + 1
    assert run["cost_usd"] == pytest.approx(0.002) and run["input_tokens"] == 200
    assert "D1" not in sent[0]                                        # the model never sees a document ID


# --- Planted cases, the command and the report -------------------------------------------

def conflict_reply(text):
    """Calls every pair a conflict and quotes each statement."""
    said = re.findall(r"^Statement: (.*)$", text, re.M)
    return [answer(n + 1, a=said[2 * n], b=said[2 * n + 1]) for n in range(len(said) // 2)]


def run_command(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["find-conflicts", *args])
    dc.main()


def test_planted_cases_are_labelled_and_saved_apart(model, files, monkeypatch):
    data = json.loads(dc.PLANTED.read_text())
    assert data["label"] == "planted, synthetic, not from the dataset"
    assert sorted(c["expected"] == "CONFLICT" for c in data["cases"]) == [False] * 3 + [True] * 3
    sent = model(conflict_reply)
    dc.save_results("real", {"marker": 1})
    monkeypatch.setattr(dc, "report", lambda results: "")
    run_command(monkeypatch, "--planted", "--model", "claude-haiku-5-5")
    saved = dc.load_results()
    assert saved["real"] == {"marker": 1} and "planted" not in sent[0].lower()
    s = dc.summary(saved["planted"])
    assert s["outcomes"] == {"CAUGHT": 3, "FALSE_ALARM": 3}


def test_a_dry_run_pays_nothing_and_saves_nothing(model, files, monkeypatch, capsys):
    sent = model(conflict_reply)
    run_command(monkeypatch, "--dry-run", "--model", "claude-haiku-5-5")
    out = capsys.readouterr().out
    assert "7 documents" in out and "about $0." in out and "DOC-98" not in out
    assert not sent and not list(files.iterdir())


def test_a_run_over_the_limit_or_without_a_price_stops_first(model, files, monkeypatch):
    sent = model(conflict_reply)
    with pytest.raises(SystemExit):
        run_command(monkeypatch, "--planted", "--model", "no-known-price")
    monkeypatch.setattr(dc, "MAX_COST", dc.Decimal(0))
    with pytest.raises(SystemExit):
        run_command(monkeypatch, "--planted", "--model", "claude-haiku-5-5")
    assert not sent


def test_the_report_is_rebuilt_from_saved_results(files, monkeypatch):
    run_command(monkeypatch, "--report")
    assert dc.REPORT.read_text().count("Not run yet.") == 2


# --- The page ----------------------------------------------------------------------------

def real_run(conn, *items):
    return {"date": "2026-12-29T10:00:00+00:00", "model": "claude-haiku-5-5", "prompt_version": "v", "calls": 1,
            "cost_usd": 0.01, "input_tokens": 1, "output_tokens": 1, "pairs": 12, "statements": 9, "documents": 7,
            "top_k": 5, "fingerprint": dc.fingerprint(dc.load_passages(conn)), "items": list(items)}


def test_the_page_says_when_nothing_was_run(get):
    page = get()
    assert page.status_code == 200 and "not run yet" in page.text and "found no conflicts" not in page.text


def test_the_page_says_when_nothing_was_found(get, conn):
    dc.save_results("real", real_run(conn))
    page = get().text
    assert "<h1>Compared 12 pairs, found no conflicts</h1>" in page and "documents changed" not in page
    dc.save_results("real", {**real_run(conn), "fingerprint": "old"})
    assert "The documents changed since this run" in get().text


def test_the_page_shows_both_sides_and_keeps_planted_cases_apart(get, conn):
    good = dc.as_item(PAIR, dc.Comparison(**answer(1, a="14 days", b="30 days")))
    bad = dc.as_item(PAIR, dc.Comparison(**answer(1, a="made up", b="30 days"))) | {"pair": "R2"}
    dc.save_results("real", real_run(conn, bad, good))
    dc.save_results("planted", real_run(conn, {**good, "pair": "P1", "kind": "refund window", "expected": "CONFLICT"}))
    page = get().text
    real, planted = page.split('id="planted"')
    assert "<h1>2 possible conflicts between documents</h1>" in real
    assert "[D1§1]" in real and "[D2§1]" in real and "Which one applies?" in real
    assert real.index('id="R1"') < real.index('id="R2"')              # supported first
    assert real.count("Not supported by its sources") == 1 and "made up" in real
    assert "Refund window" not in real and "Refund window" in planted and "not from the project" in planted
    assert "Caught 1 of 1 planted conflicts" in planted
