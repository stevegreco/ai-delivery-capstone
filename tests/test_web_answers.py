"""W8-19: an answer leads with the answer. Stand-ins for the model, so nothing is spent."""

import re
from types import SimpleNamespace as Made

import pytest
from fastapi.testclient import TestClient

from delivery_assurance.web import ask
from delivery_assurance.web.app import app

CALL = Made(model="m", input_tokens=1, output_tokens=1, latency_ms=1, cost_usd=0.01, call_id=1, prompt_version="p@v1")
TEXTS = ("Lead claim.", "Second claim.", "Third claim.")
GROUP = "Check before relying on"


def grounded(status: str, verdicts: str, pack=None, texts=TEXTS):
    """verdicts: one letter per claim, S(upported) or P(artial); empty when nothing was checked."""
    names = {"S": "SUPPORTED", "P": "PARTIAL"}
    return Made(status=status, pack=pack, error=None, output_id=7, answer_call=CALL, judge_call=CALL, problems=[],
                answer=Made(claims=[Made(text=t, cites=[1]) for t in texts], not_covered=[]),
                verdicts=[Made(claim=n, verdict=names[v], reason=f"Reason {n}.") for n, v in enumerate(verdicts, 1)])


def shown(monkeypatch, url: str, status: str, verdicts: str) -> str:
    packs = []
    monkeypatch.setattr(ask, "ground", lambda pack, **k: packs.append(pack) or grounded(status, verdicts, pack))
    client = TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"})
    page = client.post(url, data={"q": "What happens after a payment timeout?"})
    assert page.status_code == 200, page.text
    return page.text


def headline(page: str) -> str | None:
    found = re.search(r'<p class="lead[^"]*">(.*?)</p>', page, re.DOTALL)
    return found and found[1]


def test_claims_are_sorted_by_what_the_checker_said():
    r = ask.reading(grounded("FLAGGED", "SPS"))
    assert r["headline"] and r["lead"]["text"] == TEXTS[0]
    assert [c["text"] for c in r["rest"]] == [TEXTS[2]] and [c["text"] for c in r["doubtful"]] == [TEXTS[1]]


def test_an_unchecked_answer_has_no_headline_and_keeps_its_order():
    r = ask.reading(grounded("ERROR", ""))
    assert not r["headline"] and [c["text"] for c in r["rest"]] == list(TEXTS[1:]) and not r["doubtful"]


def test_no_claims_means_nothing_to_read():
    assert ask.reading(grounded("OK", "", texts=())) is None


def test_a_supported_answer_opens_with_the_answer(monkeypatch):
    page = shown(monkeypatch, "/ask", "OK", "SSS")
    assert TEXTS[0] in headline(page) and GROUP not in page and "Why the checker doubted it" not in page


def test_a_doubted_detail_moves_below_with_its_passage_and_no_warning_on_top(monkeypatch):
    page = shown(monkeypatch, "/ask", "FLAGGED", "SPS")
    assert TEXTS[0] in headline(page) and "Its source" not in page
    before, group = page.split(GROUP)
    assert TEXTS[2] in before and TEXTS[1] not in before
    assert TEXTS[1] in group and "Reason 2." in group and "gateway timeout does not prove" in group


def test_a_doubted_lead_gets_the_warning_and_no_headline(monkeypatch):
    page = shown(monkeypatch, "/ask", "FLAGGED", "PSS")
    assert headline(page) is None and GROUP not in page
    assert page.index("Its source") < page.index(TEXTS[0]) < page.index("Reason 1.")


def test_a_blocked_answer_is_not_presented_as_one(monkeypatch):
    page = shown(monkeypatch, "/ask", "BLOCKED", "")
    assert headline(page) is None and 'variant="danger"' in page and "Why the checker doubted it" not in page


def test_the_details_name_each_claim_by_its_words(monkeypatch):
    """The card reorders claims, so "Claim 2" would point at nothing."""
    page = shown(monkeypatch, "/ask", "FLAGGED", "SPS")
    details = page[page.index("How this answer was made"):]
    assert f"“{TEXTS[1]}” Partially supported." in details and "Claim 2" not in details


@pytest.mark.parametrize("answered", [True, False])
def test_a_failed_call_says_so_claims_no_check_and_still_shows_its_cost(monkeypatch, answered):
    def failed(pack, **_):
        made = grounded("ERROR", "", pack)
        made.judge_call, made.error = None, "MalformedOutput: cut off"
        made.answer = made.answer if answered else None
        return made
    monkeypatch.setattr(ask, "ground", failed)
    client = TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"})
    page = client.post("/ask", data={"q": "What happens after a payment timeout?"}).text
    assert "be finished." in page and "cut off" in page and "$0.0100" in page
    assert "A second AI call compared" not in page and (TEXTS[0] in page) == answered


def test_a_search_never_calls_a_model(monkeypatch):
    monkeypatch.setattr(ask, "ground", lambda *a, **k: pytest.fail("a search must not call a model"))
    client = TestClient(app, base_url="http://localhost")
    assert "Answer from this evidence (paid)" in client.get("/ask", params={"q": "Which defects block a release?"}).text
