"""W4-01: the Doc 05 workflow diagram as data. No LLM call: checks the reply
parser offline and the committed result of the one paid read."""

import json

import pytest

from delivery_assurance.diagram import FIGURES, parse_reply


def test_parser_accepts_a_fenced_linear_flow():
    reply = '```json\n{"kind": "linear_flow", "steps": [{"order": 1, "label": "A"},' \
            ' {"order": 2, "label": "B"}], "edges": [{"from": 1, "to": 2}], "unreadable": []}\n```'
    assert [s["label"] for s in parse_reply(reply)["steps"]] == ["A", "B"]


@pytest.mark.parametrize("bad", [
    "I could not read the figure.",                                              # no JSON
    '{"steps": [{"order": 2, "label": "A"}], "edges": []}',                      # not 1..n
    '{"steps": [{"order": 1, "label": " "}], "edges": []}',                      # empty label
    '{"steps": [{"order": 1, "label": "A"}], "edges": [{"from": 1, "to": 9}]}',  # dangling edge
])
def test_parser_rejects_malformed_replies(bad):
    with pytest.raises((ValueError, KeyError)):
        parse_reply(bad)


def test_committed_workflow_has_steps_and_a_citation():
    record = json.loads((FIGURES / "DOC-05-F1.json").read_text())
    assert [s["label"] for s in record["steps"]] == [
        "Requirement", "Acceptance Criteria", "Traceability", "Test Generation",
        "Execution", "Evidence", "Release Decision"]
    assert len(record["edges"]) == 6
    cite = record["citation"]
    assert (cite["document_id"], cite["section"], cite["page"]) == ("DOC-05", "3.3", 4)
    assert record["also_appears_in"][0]["document_id"] == "DOC-01"
    assert record["read_by"]["prompt_version"] == "workflow-diagram@v1"
