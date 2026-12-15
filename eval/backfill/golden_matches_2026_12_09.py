"""One-off (W8-05, D6): load the golden matches made before golden_match existed, and the
verdicts from the 2026-12-15 check. Source: eval/results/golden-scorecard.md (the matches) and
eval/results/test-generation.md (the verdicts). The LLM's own reasons were never kept.

    uv run python eval/backfill/golden_matches_2026_12_09.py

Safe to run twice: it stops if the runs are already stored. No LLM calls.
"""

import sys

from sqlalchemy import text

from delivery_assurance.db import get_engine
from delivery_assurance.gen_tests_cli import GOLDEN_ACS
from delivery_assurance.golden import load_scenarios
from delivery_assurance.golden_match import ensure_golden_tables, give_verdict, load_runs, save_matches
from delivery_assurance.golden_tests import expected_items

REVIEWER = "Claude (at Steve's request, not independent)"
V2_TESTS = (67, 92)            # the test-generation@v2 run
# golden: (llm_call that matched it, usable tests, [(LLM's match, verdict, reassigned to, reason)])
RUNS = {
    "G-005": (1754, 5, [
        (75, "AGREE", None, "Sends the identical request twice and checks for one transaction and one charge"),
        (78, "AGREE", None, "Weak: creates the situation, but the expected result is only a placeholder. "
                            "ADR 0006 allows that"),
        (77, "AGREE", None, "Forces the timeout and tries again before reconciliation. No step observes "
                            "reconciliation finishing, as v1's T46 did"),
        (76, "AGREE", None, "One charge at the processor after a timeout and retry")]),
    "G-009": (1755, 13, [
        (80, "AGREE", None, "Step-up, then the action, then its result"),
        (85, "AGREE", None, "Action attempted without step-up; checks it had no effect"),
        (None, "AGREE", None, "No v2 test for G-009 uses an expired or revoked session or token"),
        (87, "REASSIGN", 83, "T87's user also skips step-up, so the test could pass with no privilege check "
                             "at all. T83 completes step-up first, though its expected result is a placeholder"),
        (84, "AGREE", None, "Retrieves the evidence and checks the required fields")]),
}


def main() -> None:
    goldens = {s.id: s for s in load_scenarios()}
    with get_engine().begin() as conn:       # all of it or none of it
        ensure_golden_tables(conn)
        if any(load_runs(conn, call) for call, _, _ in RUNS.values()):
            sys.exit("Already loaded; nothing changed.")
        for golden, (call, usable, rows) in RUNS.items():
            scored_at = conn.execute(text(
                "SELECT called_at FROM llm_call WHERE id = :c AND prompt_version = 'golden-test-match@v1'"),
                {"c": call}).scalar_one()
            tests = conn.execute(text("""
                SELECT t.id, a.status = 'APPROVED' AS linked FROM test_candidate t
                LEFT JOIN acceptance_criterion a ON a.external_id = t.source_ac
                WHERE t.source_ac = ANY(:acs) AND t.id BETWEEN :lo AND :hi AND t.check_status <> 'BLOCKED'
                ORDER BY t.id"""), {"acs": list(GOLDEN_ACS[golden]), "lo": V2_TESTS[0],
                                    "hi": V2_TESTS[1]}).all()
            items = expected_items(goldens[golden].expected_analysis)
            assert (len(tests), len(items)) == (usable, len(rows)), (golden, len(tests), len(items))
            save_matches(conn, golden, call, [(i, r[0], None) for i, r in zip(items, rows)],
                         [t.id for t in tests], all(t.linked for t in tests), created_at=scored_at)
            [run] = load_runs(conn, call)
            for item, (_, verdict, test, reason) in zip(run.items, rows):
                give_verdict(conn, item.match["id"], verdict, REVIEWER, reason, test)
            [run] = load_runs(conn, call)
            print(f"{golden}: {len(items)} matches, {run.checked} verdicts; "
                  f"LLM {run.original}, after checking {run.corrected}")


if __name__ == "__main__":
    main()
