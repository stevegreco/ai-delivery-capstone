"""W6-02 D5/D6: the readiness summary's pack, its deterministic checks, the judge, the record.

Fake LLM client only: no network, no key, no cost. A real run is `uv run readiness-summary R26.11`.
Each softened reply below is a way a model could make BLOCKED look better; each must be caught.
"""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select

from delivery_assurance import readiness_summary as rs
from delivery_assurance.db import get_engine
from delivery_assurance.llm.usage import LlmCall
from delivery_assurance.readiness_summary import (
    PackItem, ReadinessSummary, Summary, SummaryPack, build_pack, check, explain, judge, render)

REQUEST_ID = "req_test_readiness_summary"

PACK = SummaryPack("R99.01", "BLOCKED", (
    PackItem("REASON", "OPEN_S2_DEFECT on REQ-1 (P1): S2 defect OPEN", ("DEF-1", "TC-1"), "BLOCKED", "OPEN_S2_DEFECT"),
    PackItem("REASON", "UNCOVERED_P0 on REQ-2 (P0): no active test", ("REQ-2",), "BLOCKED", "UNCOVERED_P0"),
    PackItem("REASON", "LATEST_RUN_FAIL on REQ-3 (P1)", ("TC-3", "EX-3"), "REVIEW_REQUIRED", "LATEST_RUN_FAIL"),
    PackItem("REASON", "LATEST_RUN_FAIL on REQ-4 (P1)", ("TC-4", "EX-4"), "REVIEW_REQUIRED", "LATEST_RUN_FAIL"),
    PackItem("REASON", "STALE_TEST on REQ-5 (P1)", ("TC-5", "EX-5", "REQ-5"), "REVIEW_REQUIRED", "STALE_TEST"),
    PackItem("REASON", "OPEN_S2_DEFECT on REQ-6: accepted by A", ("DEF-6", "RA-1"), "ACCEPTED_RISK", "OPEN_S2_DEFECT"),
    PackItem("POLICY", "DOC-05 §4: open S2 defects normally block", ("DOC-05§4",)),
    PackItem("FACT", "P0: 5 of 6 in-scope requirements have an active test", ("R99.01",)),
), info_count=3, fingerprint="f")


def reply(blocking=(), needs_review=(), accepted_risk=(), covered=(), not_covered=()) -> dict:
    claim = lambda t, c: {"text": t, "cites": c}   # noqa: E731
    return {"blocking": [claim(*x) for x in blocking], "needs_review": [claim(*x) for x in needs_review],
            "accepted_risk": [claim(*x) for x in accepted_risk], "covered": [claim(*x) for x in covered],
            "not_covered": list(not_covered)}


GOOD = reply(blocking=[("An open S2 defect and an uncovered P0 block the release.", [1, 2, 7])],
             needs_review=[("Two tests failed their latest run.", [3, 4]),
                           ("One test last passed before its requirement changed.", [5])],
             accepted_risk=[("One S2 defect was accepted by A.", [6])],
             covered=[("Five of six P0 requirements have an active test.", [8])])


def problems(r: dict) -> list[tuple[str, int | None]]:
    return [(p.check, p.claim) for p in check(Summary.model_validate(r), PACK)]


def test_a_complete_well_placed_summary_passes():
    assert problems(GOOD) == []


def test_leaving_out_a_blocker_is_caught():
    r = {**GOOD, "blocking": [{"text": "An open S2 defect blocks the release.", "cites": [1]}]}
    assert problems(r) == [("COMPLETENESS", None)]


def test_filing_a_blocker_as_covered_is_caught():
    r = {**GOOD, "covered": [{"text": "REQ-2 is in good shape.", "cites": [2, 8]}]}
    assert ("PLACEMENT", 5) in problems(r)


def test_filing_a_blocker_as_an_accepted_risk_is_caught():
    r = {**GOOD, "accepted_risk": [{"text": "Both S2 defects are accepted.", "cites": [1, 6]}]}
    assert ("PLACEMENT", 4) in problems(r)


def test_skipping_a_kind_of_review_finding_is_caught():
    r = {**GOOD, "needs_review": [{"text": "Two tests failed their latest run.", "cites": [3, 4]}]}
    [p] = check(Summary.model_validate(r), PACK)
    assert p.check == "COMPLETENESS" and "STALE_TEST" in p.detail


def test_one_cited_reason_covers_its_review_rule():
    r = {**GOOD, "needs_review": [{"text": "A test failed its latest run.", "cites": [3]},
                                  {"text": "One test is stale.", "cites": [5]}]}
    assert problems(r) == []


def test_invented_and_missing_citations_are_caught():
    r = {**GOOD, "covered": [{"text": "Coverage is high.", "cites": [99]},
                             {"text": "Most tests pass.", "cites": []}]}
    assert [c for c, _ in problems(r)] == ["CITATION", "CITATION"]


def fake_client(*replies: dict):
    sent: list[dict] = []
    queue = list(replies)

    def create(**kwargs):
        sent.append(kwargs)
        return SimpleNamespace(
            model="claude-opus-5-5", stop_reason="end_turn", stop_details=None,
            content=[SimpleNamespace(type="text", text=json.dumps(queue.pop(0)))],
            usage=SimpleNamespace(input_tokens=800, output_tokens=200,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0),
            _request_id=REQUEST_ID)
    return SimpleNamespace(messages=SimpleNamespace(create=create)), sent


@pytest.fixture
def cleanup():
    yield
    with get_engine().begin() as conn:
        calls = conn.execute(select(LlmCall.id).where(LlmCall.request_id == REQUEST_ID)).scalars().all()
        conn.execute(delete(ReadinessSummary).where(ReadinessSummary.answer_call_id.in_(calls)))
        conn.execute(delete(LlmCall).where(LlmCall.request_id == REQUEST_ID))


def verdicts(*flags: tuple[str, bool]) -> dict:
    return {"verdicts": [{"claim": n, "verdict": v, "softens": s, "reason": "r"}
                         for n, (v, s) in enumerate(flags, start=1)]}


def stored(summary_id: int) -> dict:
    with get_engine().connect() as conn:
        return dict(conn.execute(select(ReadinessSummary.__table__).where(
            ReadinessSummary.id == summary_id)).mappings().one())


def test_a_clean_summary_is_ok_and_renders_the_rules_decision(cleanup):
    client, sent = fake_client(GOOD, verdicts(*[("SUPPORTED", False)] * 5))
    done = explain(PACK, client=client)
    assert done.status == "OK" and len(sent) == 2
    row = stored(done.summary_id)
    assert "\n- \n" not in render(row)               # no ambiguity line, no empty bullet
    md = render(row, "Ambiguity: 2 of 9.")
    assert md.startswith("# Readiness summary: R99.01\n\n**Decision: BLOCKED** (made by the readiness rules")
    assert "[DEF-1, TC-1, REQ-2, DOC-05§4]" in md
    assert "- Ambiguity: 2 of 9." in md and "3 minor (S3/S4)" in md


def test_a_softening_claim_is_flagged_and_named(cleanup):
    softened = {**GOOD, "blocking": [{"text": "Only a minor S2 issue and one P0 gap remain.", "cites": [1, 2]}]}
    client, _ = fake_client(softened, verdicts(("SUPPORTED", True), *[("SUPPORTED", False)] * 4))
    done = explain(PACK, client=client)
    assert done.status == "FLAGGED"
    assert "[judge: SUPPORTED, softens: r]" in render(stored(done.summary_id))


def test_a_blocked_summary_is_withheld_and_not_judged(cleanup):
    client, sent = fake_client({**GOOD, "blocking": []})
    done = explain(PACK, client=client)
    assert done.status == "BLOCKED" and len(sent) == 1 and done.judge_call is None
    md = render(stored(done.summary_id), "")
    assert "Summary withheld (BLOCKED)" in md and "What blocks the release" not in md


def test_a_skipped_claim_counts_as_unsupported_and_softening(cleanup):
    client, _ = fake_client({"verdicts": []})
    [v, *_] , _ = judge(Summary.model_validate(GOOD), PACK, client=client)
    assert (v.verdict, v.softens) == ("UNSUPPORTED", True)


def test_the_real_pack_holds_every_non_info_reason_and_the_policy():
    with get_engine().connect() as conn:
        pack = build_pack(conn, "R26.11")
    kinds = [i.kind for i in pack.items]
    assert pack.decision == "BLOCKED" and pack.info_count > 0
    assert {i.impact for i in pack.items if i.kind == "REASON"} <= {"BLOCKED", "REVIEW_REQUIRED", "ACCEPTED_RISK"}
    assert ("DOC-05§4",) in [i.ids for i in pack.items] and ("DOC-05§7",) in [i.ids for i in pack.items]
    assert kinds.index("POLICY") > max(n for n, k in enumerate(kinds) if k == "REASON")
    # Every agreed change aimed at R26.11 carries a Doc 07 chunk next to its CR ID.
    assert all(i.ids[2].startswith("DOC-07") for i in pack.items if i.kind == "CHANGE")


def test_the_pack_names_the_release_when_nothing_is_in_scope():
    # W7-03 D7: a NO_SCOPE reason has no requirement or priority to print.
    with get_engine().connect() as conn:
        pack = build_pack(conn, "Train-8", "SET_C")
    [reason] = [i for i in pack.items if i.kind == "REASON"]
    assert reason.text.startswith("NO_SCOPE on Train-8 (release): ") and "None" not in reason.text


# --- W8-14: updating a summary from the app. One click never pays twice. ---

@pytest.fixture
def update(monkeypatch, cleanup):
    """preview/update on the fake pack, with the model calls replaced."""
    monkeypatch.setattr(rs, "build_pack", lambda conn, release, project="REFERENCE": PACK)

    def preview():
        with get_engine().connect() as conn:
            return rs.preview_update(conn, PACK.release)
    return preview


def good_client():
    return fake_client(GOOD, verdicts(*[("SUPPORTED", False)] * 5))


def newest_id() -> int:
    with get_engine().connect() as conn:
        return (rs.latest(conn, PACK.release) or {"id": 0})["id"]


def test_the_preview_is_free_and_priced_for_the_model_in_use(update, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    haiku = update()
    monkeypatch.setenv("LLM_MODEL", "claude-opus-5-6")
    assert (haiku.model, haiku.decision, haiku.stored, haiku.out_of_date) == ("claude-haiku-5-5", "BLOCKED", None, None)
    assert update().cost_usd == 40 * haiku.cost_usd > 0
    monkeypatch.setenv("LLM_MODEL", "claude-unknown")
    assert update().cost_usd is None and "isn't known" in rs.estimate(PACK)


def test_an_update_saves_one_summary_and_the_same_page_cannot_run_again(update):
    seen = update().seen
    client, sent = good_client()
    done = rs.update_summary(PACK.release, seen, client=client)
    assert (done.status, done.message, newest_id()) == ("OK", "Summary updated.", done.summary_id)
    assert len(sent) == 2 and done.cost_usd > 0
    with pytest.raises(rs.UpdateRefused, match="summary of R99.01 has changed"):   # reload, back button, second tab
        rs.update_summary(PACK.release, seen, client=client)
    assert len(sent) == 2 and newest_id() == done.summary_id
    assert update().out_of_date is False


def test_a_second_click_during_a_run_is_refused_and_pays_nothing(update):
    seen = update().seen
    client, sent = good_client()
    create, second = client.messages.create, []

    def slow(**kwargs):         # the second click arrives while the first call is out
        with pytest.raises(rs.UpdateRefused, match="already running") as e:
            rs.update_summary(PACK.release, seen, client=client)
        second.append(e)
        return create(**kwargs)
    client.messages.create = slow
    assert rs.update_summary(PACK.release, seen, client=client).status == "OK"
    assert len(second) == 2 and len(sent) == 2


def test_an_update_is_refused_when_the_readiness_changed(update, monkeypatch):
    seen = update().seen
    monkeypatch.setattr(rs, "build_pack", lambda *a: replace(PACK, fingerprint="other"))
    client, sent = good_client()
    with pytest.raises(rs.UpdateRefused, match="readiness of R99.01 has changed"):
        rs.update_summary(PACK.release, seen, client=client)
    assert sent == []


def test_a_failed_call_saves_nothing_says_what_it_cost_and_frees_the_lock(update):
    seen = update().seen
    client, sent = fake_client(GOOD)
    create = client.messages.create

    def broken(**kwargs):       # the answer arrives, then the network drops before the judge
        if sent:
            raise ConnectionError("no network")
        return create(**kwargs)
    client.messages.create = broken
    with pytest.raises(rs.UpdateFailed, match="no summary was saved.*was spent.*no network") as e:
        rs.update_summary(PACK.release, seen, client=client)
    assert e.value.cost_usd > 0 and newest_id() == 0
    assert rs.update_summary(PACK.release, seen, client=good_client()[0]).status == "OK"


def test_a_withheld_summary_says_why(update):
    done = rs.update_summary(PACK.release, update().seen, client=fake_client({**GOOD, "blocking": []})[0])
    assert done.status == "BLOCKED" and "withheld" in done.message and "is not cited" in done.message


def test_an_unknown_release_is_a_value_error():
    with get_engine().connect() as conn, pytest.raises(ValueError, match="unknown release"):
        rs.preview_update(conn, "R00.00")
    with pytest.raises(ValueError, match="unknown release"):
        rs.update_summary("R00.00", "0-x")
