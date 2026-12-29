"""W8-17: fixed rules sort a release's reasons by who can clear them, and pick the next step.
Everything rolls back. No LLM calls."""

import pytest
from sqlalchemy import insert, text

from delivery_assurance import ac_labels
from delivery_assurance.llm import model_for
from delivery_assurance.llm.usage import UsageBase
from delivery_assurance.llm.usage import record as record_call
from delivery_assurance.readiness import assess
from delivery_assurance.web.next_steps import CHECK_AC, CHECK_TEST, DRAFT_TEST, REWRITE, find_work
from test_review_tests import generated
from test_web_release import conn, plain  # noqa: F401  (fixture)
from test_web_reviews import client, post  # noqa: F401  (fixture)
from test_web_reviews import conn as database  # noqa: F401  (fixture)

# ruff: noqa: F811


def work(conn, release="R26.10", project="REFERENCE"):
    return find_work(conn, assess(conn, release, project), project)


def step(conn, requirement):
    return next(s for s in work(conn).blocking if s.requirement == requirement)


@pytest.fixture
def rated(conn, monkeypatch):
    """rated("AC-0203", "TESTABLE") saves one label. Real ones are hidden, and a fresh database has none."""
    monkeypatch.setattr(ac_labels, "PROMPT_VERSION", "test-labels")
    UsageBase.metadata.create_all(conn, checkfirst=True)

    def rate(ac: str, label: str) -> None:
        found = next(c for c in ac_labels.in_scope(conn, "R26.10") if c.ac == ac)
        call = record_call(conn, provider="fake", model=model_for(ac_labels.TASK), prompt_version="test-labels",
                           prompt_hash="0" * 64, input_tokens=0, output_tokens=0, cache_read_tokens=0,
                           cache_write_tokens=0, latency_ms=0)
        conn.execute(insert(ac_labels.AcLabel).values(
            input_hash=found.input_hash, prompt_version="test-labels", label=label, reasons=[], llm_call_id=call))
    return rate


def test_work_is_sorted_by_who_can_do_it_and_nothing_is_lost(conn):
    generated(conn, requirement="REQ-059", source_ac="AC-0185")
    found = work(conn)
    blocking = [r for r in assess(conn, "R26.10", "REFERENCE").reasons if r["impact"] == "BLOCKED"]
    assert found.blocked == len(blocking) == len(found.blocking) + len(found.teams)
    kinds = {s.requirement: s.kind for s in found.blocking}
    assert kinds["REQ-059"] == CHECK_TEST and kinds["REQ-072"] == DRAFT_TEST and kinds["REQ-065"] == REWRITE
    assert [s.kind for s in found.blocking] == sorted((s.kind for s in found.blocking),
                                                      key=(CHECK_TEST, CHECK_AC, DRAFT_TEST, REWRITE).index)
    assert {r["rule"] for r, _ in found.teams} == {"OPEN_S1_DEFECT", "OPEN_S2_DEFECT"}


def test_the_clearest_criterion_comes_first_and_only_a_rated_one_is_called_that(conn, rated):
    assert not step(conn, "REQ-065").clearest
    rated("AC-0202", "INCOMPLETE")
    rated("AC-0203", "AMBIGUOUS")
    found = step(conn, "REQ-065")
    assert found.clearest and found.ac == "AC-0203"


def test_a_project_without_drafting_has_no_steps(conn):
    assert work(conn, "R24.11", "SET_A").mine == []


def test_approving_a_test_clears_the_gap(client, conn):
    ref = f"T{generated(conn, requirement='REQ-059', source_ac='AC-0185')}"
    release = "/p/REFERENCE/releases/R26.10"
    assert f'href="/review/{ref}"' in client.get(release).text
    assert "REQ-059 has no active test, so it blocks R26.10." in client.get(f"/review/{ref}").text
    before = work(conn).blocked
    assert post(client, ref, action="approve", note="Checked against its sources").status_code == 303
    assert work(conn).blocked == before - 1 and "REQ-059" not in {s.requirement for s in work(conn).mine}
    assert f'href="/review/{ref}"' not in client.get(release).text
