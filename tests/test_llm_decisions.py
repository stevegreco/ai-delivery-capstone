"""decide(): one choice question -> LLMDecision + one llm_call row.

Fake client only: no network, no key, no cost.
"""

import ast
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select

from delivery_assurance.db import get_engine
from delivery_assurance.llm import decide
from delivery_assurance.llm.openai_decisions import decision_hash, estimate_cost
from delivery_assurance.llm.usage import LlmCall

SRC = Path(__file__).parents[1] / "src" / "delivery_assurance"
QUESTION = "Is this AC testable?"
CHOICES = {"YES": "a tester can observe pass or fail", "NO": "they can't"}


def fake_client(answer):
    response = SimpleNamespace(
        model="gpt-6-luna", answers=[answer],
        usage=SimpleNamespace(
            input_tokens=1000, output_tokens=10,
            input_tokens_details=SimpleNamespace(cached_tokens=200, cache_write_tokens=100)),
        _request_id="req_dec_test")
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return response
    return SimpleNamespace(decisions=SimpleNamespace(create=create)), sent


CHOICE = SimpleNamespace(type="choice", choice="NO", confidence=0.8,
                         probabilities=[SimpleNamespace(value="YES", probability=0.2),
                                        SimpleNamespace(value="NO", probability=0.8)])


@pytest.fixture
def logged():
    ids: list[int] = []
    yield ids
    with get_engine().begin() as conn:
        conn.execute(delete(LlmCall).where(LlmCall.id.in_(ids)))


def test_choice_becomes_a_decision_and_a_row(logged):
    client, sent = fake_client(CHOICE)
    d = decide("test-dec@v1", QUESTION, "some AC", CHOICES, client=client)
    logged.append(d.call_id)

    assert (d.choice, d.confidence, d.refused) == ("NO", 0.8, False)
    assert d.probabilities == {"YES": 0.2, "NO": 0.8}
    # What went over the wire: one named choice question, labels in order with descriptions.
    q = sent["questions"][0]
    assert (q["type"], q["name"], q["instructions"]) == ("choice", "label", QUESTION)
    assert q["choices"] == [{"value": "YES", "description": CHOICES["YES"]},
                            {"value": "NO", "description": CHOICES["NO"]}]
    with get_engine().connect() as conn:
        r = conn.execute(select(LlmCall).where(LlmCall.id == d.call_id)).one()
    assert (r.provider, r.model, r.effort, r.stop_reason) == ("openai", "gpt-6-luna", None, "choice")
    # 1000 input incl. 200 cached + 100 cache-write -> 700 uncached.
    assert (r.input_tokens, r.cache_read_tokens, r.cache_write_tokens) == (700, 200, 100)
    # The column keeps 6 decimals; a Decisions call costs fractions of a cent.
    assert r.cost_usd == round(estimate_cost("gpt-6-luna", 700, 10, 200, 100), 6)


def test_refusal_is_returned_not_raised(logged):
    client, _ = fake_client(SimpleNamespace(type="refusal", name="label"))
    d = decide("test-dec@v1", QUESTION, "some AC", CHOICES, client=client)
    logged.append(d.call_id)
    assert d.refused and d.choice is None and d.probabilities == {}


def test_hash_changes_when_a_label_description_changes():
    assert decision_hash(QUESTION, CHOICES) != decision_hash(QUESTION, {**CHOICES, "NO": "nope"})


def test_cost_arithmetic():
    # One million of each: 0.10 + 0.50 + 0.01 + 0.125
    assert estimate_cost("gpt-6-luna", *[1_000_000] * 4) == Decimal("0.735")


def test_only_the_adapter_imports_openai():
    """ADR 0003: provider isolation, same check as for anthropic."""
    offenders = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            if any(n.split(".")[0] == "openai" for n in names):
                offenders.append(path.relative_to(SRC).as_posix())
    assert set(offenders) == {"llm/openai_decisions.py"}
