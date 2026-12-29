"""W8-24: requirement extraction and its page. A fake model answers, so nothing is paid for."""

import json
import sys
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from delivery_assurance import requirement_extraction as rx
from delivery_assurance.db import get_engine
from delivery_assurance.llm import LLMResult, MalformedOutput
from delivery_assurance.web import extraction as extraction_web
from delivery_assurance.web.app import app

if TestClient(app, base_url="http://localhost").get("/extraction").status_code == 404:
    app.include_router(extraction_web.router)       # until app.py registers it


def passage(doc="DOC-01", n=1, body="Refunds must finish within 5 days.\n\nThe platform must log each refund."):
    return rx.Passage(f"{doc}§{n}", doc, "Test spec", "1.0", str(n), "Refunds", 1, 1, body)


def item(**changes) -> dict:
    return {"statement": "Refunds must finish within 5 days.", "kind": "rule", "actor": None, "condition": None,
            "dependencies": [], "source": 1, "quote": "Refunds must finish within 5 days.", **changes}


def reply(*items) -> str:
    return json.dumps({"items": list(items)})


@pytest.fixture
def files(tmp_path, monkeypatch):
    """Results, report and expected answers in a temporary folder."""
    for name in ("RESULTS", "REPORT", "EXPECTED"):
        monkeypatch.setattr(rx, name, tmp_path / getattr(rx, name).name)
    monkeypatch.setattr(rx, "ROOT", tmp_path)
    rx.EXPECTED.write_text("doc_id,section,expected_requirement,actor,note\n")
    return tmp_path


@pytest.fixture
def model(monkeypatch):
    """The fake model: set `text` to its answer, read `inputs` for what it was sent."""
    class Fake:
        text, inputs = reply(item()), []

    def complete(prompt_version, instructions, user_input, *, output_schema, model):
        fake.inputs.append(user_input)
        return LLMResult(fake.text, model, "end_turn", 100, 50, 0, 0, 10, Decimal("0.001"), prompt_version, "hash", 7)
    fake = Fake()
    fake.inputs = []
    monkeypatch.setattr(rx, "complete", complete)
    return fake


# --- Checks ---

@pytest.mark.parametrize("changes, reason", [
    ({}, None),
    ({"quote": "Refunds  must finish\nwithin 5 days."}, None),               # only whitespace differs
    ({"quote": "Refunds must finish quickly."}, "The quote is not in the cited passage."),
    ({"quote": " "}, "It has no quote."),
    ({"statement": "Refunds must finish within 7 days."}, "Not in the cited passage: 7."),
    ({"condition": "After 30 days"}, "Not in the cited passage: 30."),
    ({"source": 2}, "It cites passage 2, which the AI was never given."),
    ({"source": 0}, "It cites passage 0, which the AI was never given."),
])
def test_each_check(changes, reason):
    result = rx.checked(rx.ExtractedItem(**item(**changes)), [passage()])
    assert result["reasons"] == ([reason] if reason else [])
    assert result["support"] == ("UNSUPPORTED" if reason else "SUPPORTED")


def test_code_maps_the_passage_number_to_a_chunk():
    result = rx.checked(rx.ExtractedItem(**item(source=2)), [passage(n=1, body="Other."), passage(n=2)])
    assert (result["chunk_id"], result["citation"]) == ("DOC-01§2", "DOC-01 v1.0 §2 p.1 [DOC-01§2]")


# --- Input ---

def test_paragraphs_repeated_in_most_documents_are_not_sent():
    same = "The same text\nin every document."
    docs = {d: [passage(d, 1, f"Only in {d}.\n\n{same}"), passage(d, 2, same)] for d in ("DOC-01", "DOC-02", "DOC-03")}
    docs["DOC-01"].append(passage("DOC-01", 3, "In one document."))
    boilerplate = rx.find_boilerplate(docs)
    assert boilerplate == {"The same text in every document."}
    assert [p.body for p in rx.without_boilerplate(docs["DOC-01"], boilerplate)] == ["Only in DOC-01.", "In one document."]


def test_text_in_half_of_the_documents_or_in_a_single_one_is_sent():
    docs = {d: [passage(d, 1, "Shared." if d < "DOC-03" else d)] for d in ("DOC-01", "DOC-02", "DOC-03", "DOC-04")}
    assert rx.find_boilerplate(docs) == set()
    assert rx.find_boilerplate({"DOC-01": [passage()]}) == set()


def test_only_current_documents_are_read():
    with get_engine().connect() as conn:
        docs = rx.load_passages(conn)
    assert list(docs) == [f"DOC-0{n}" for n in range(1, 8)]
    assert all(p.doc_id == d for d, passages in docs.items() for p in passages)


# --- A run ---

def test_unsupported_items_are_kept_and_marked(files, model):
    model.text = reply(item(), item(statement="Refunds must finish within 9 days."))
    assert rx.run({"DOC-01": [passage()]}, say=lambda _: None, model="fake") == []
    [doc] = rx.load_results()
    assert [i["support"] for i in doc["items"]] == ["SUPPORTED", "UNSUPPORTED"]
    assert doc["items"][1]["statement"] == "Refunds must finish within 9 days."      # not repaired
    assert (doc["model"], doc["prompt_version"], doc["cost_usd"]) == ("fake", rx.PROMPT_VERSION, 0.001)
    assert "[1] Section 1: Refunds" in model.inputs[0]


def test_a_second_run_replaces_only_its_own_document(files, model):
    rx.run({"DOC-01": [passage()], "DOC-02": [passage("DOC-02")]}, say=lambda _: None, model="fake")
    model.text = reply()
    rx.run({"DOC-02": [passage("DOC-02")]}, say=lambda _: None, model="fake")
    assert [(d["doc_id"], len(d["items"])) for d in rx.load_results()] == [("DOC-01", 1), ("DOC-02", 0)]


def test_a_reply_that_breaks_the_schema_is_rejected_and_the_saved_result_stays(files, model):
    rx.run({"DOC-01": [passage()]}, say=lambda _: None, model="fake")
    model.text = '{"items": [{"statement": "half"}]}'
    with pytest.raises(MalformedOutput):
        rx.extract([passage()], model="fake")
    assert rx.run({"DOC-01": [passage()]}, say=lambda _: None, model="fake") == ["DOC-01"]
    assert len(rx.load_results()[0]["items"]) == 1


# --- Command ---

def command(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["extract-requirements", *args])
    rx.main()


def test_dry_run_calls_no_model(files, model, monkeypatch, capsys):
    command(monkeypatch, "--dry-run", "--doc", "DOC-01", "--doc", "DOC-06")
    out = capsys.readouterr().out
    assert "=== DOC-01" in out and "=== DOC-06" in out and "=== DOC-02" not in out
    assert "Estimated cost: $" in out
    assert model.inputs == [] and not rx.RESULTS.exists()


def test_the_archived_document_is_refused(files, model, monkeypatch):
    with pytest.raises(SystemExit, match="Not a current document: DOC-98"):
        command(monkeypatch, "--doc", "DOC-98")
    assert model.inputs == []


def test_report_is_rebuilt_from_saved_results(files, model, monkeypatch):
    with pytest.raises(SystemExit, match="No saved results"):
        command(monkeypatch, "--report")
    model.text = reply(item(), item(quote="made up"))
    rx.run({"DOC-01": [passage()]}, say=lambda _: None, model="fake")
    model.inputs.clear()
    command(monkeypatch, "--report")
    md = rx.REPORT.read_text()
    assert "1 supported and 1 unsupported" in md and "Not scored yet" in md
    assert "The quote is not in the cited passage." in md
    assert model.inputs == []


# --- Scoring ---

def test_not_scored_until_the_owner_adds_expected_answers(files, model):
    rx.run({"DOC-01": [passage()]}, say=lambda _: None, model="fake")
    assert rx.score_text(rx.score(rx.load_results())) == "Not scored yet"
    with rx.EXPECTED.open("a") as f:
        f.write("DOC-01,1,Refunds finish within 5 days,,\nDOC-01,2,Refunds finish within 5 days,,\n")
    result = rx.score(rx.load_results())
    assert rx.score_text(result) == "1 of 2 expected requirements found"
    assert [m["section"] for m in result["missed"]] == ["2"]


# --- Page ---

def test_page_without_results(files):
    response = TestClient(app, base_url="http://localhost").get("/extraction")
    assert response.status_code == 200
    assert "<h1>No requirements extracted yet</h1>" in response.text


def test_page_shows_each_item_with_its_source_and_mark(files, model):
    model.text = reply(item(actor="The <platform>", dependencies=["Payment settled"]), item(quote="made up"))
    rx.run({"DOC-01": [passage()]}, say=lambda _: None, model="claude-haiku-5-5")
    html = TestClient(app, base_url="http://localhost").get("/extraction").text
    assert "2 requirements found in 1 document" in html
    for shown in ("Written by AI", "Not approved, and not part of the project&#39;s requirements",
                  "The &lt;platform&gt;", "Payment settled", "DOC-01 v1.0 §1 p.1 [DOC-01§1]", "None named",
                  "The quote is not in the cited passage.", "Not scored yet", "Haiku 5.5"):
        assert shown in html or shown.replace("&#39;", "'") in html, shown
    assert html.count(">Supported</ds-badge>") == 1 and html.count(">Not supported</ds-badge>") == 1
