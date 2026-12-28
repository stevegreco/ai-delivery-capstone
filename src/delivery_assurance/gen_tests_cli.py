"""Generate test cases from the command line (W5-03).

    uv run gen-tests --ac AC-0091 [--focus "duplicate payment authorization"]
    uv run gen-tests --demo               # the six approved ACs below
    uv run gen-tests --demo --dry-run     # show the evidence packs; no LLM call, free

Two paid calls per AC: generate and judge, about $0.04 (Sonnet drafts, Haiku judges). Tests
are stored in test_candidate as DRAFT; `uv run review` is what makes one real.
"""

import argparse
from collections import Counter

from delivery_assurance.db import get_engine
from delivery_assurance.golden import load_scenarios
from delivery_assurance.test_evidence import build_test_pack, load_test_target
from delivery_assurance.test_generation import TestRun, run_tests

# D1. The goldens name no requirement, so which ACs stand for them is our choice:
# approved ACs on an approved requirement about the same behaviour.
GOLDEN_ACS = {"G-005": ("AC-0091",),                          # authorize payment, no duplicate
              "G-009": ("AC-0191", "AC-0193", "AC-0194")}     # step-up: works, refused, audited
APPROVED_IN_REVIEW = ("AC-0043-G1", "AC-0066-G1")             # W5-04 decisions #59 and #60
EST_COST_PER_AC = 0.05  # dearest logged Sonnet 5.6 draft plus Haiku 5.5 judge


def demo_set() -> list[tuple[str, str | None]]:
    """(AC, focus). A golden's ACs get the golden's request, never its expected answer (D8)."""
    requests = {s.id: s.request for s in load_scenarios()}
    return ([(ac, None) for ac in APPROVED_IN_REVIEW]
            + [(ac, requests[g]) for g, acs in GOLDEN_ACS.items() for ac in acs])


def show(run: TestRun) -> None:
    for c in run.checked:
        t = c.test
        print(f"\n  T{c.row_id} {t.test_type}: {t.title}   [{c.check_status}]")
        print(f"     setup:    {t.preconditions}")
        for n, step in enumerate(t.steps, start=1):
            print(f"     step {n}:   {step}")
        status = f" (HTTP {t.expected_status} from {t.endpoint})" if t.expected_status else ""
        print(f"     expected: {t.expected_result}{status}")
        for v in t.values:
            print(f"     value:    {v.name} = {v.value} [{v.source}]")
        print("     cites:    " + ", ".join(run.pack.hit(n).chunk_id for n in t.cites
                                             if run.pack.has(n)))
        if c.verdict:
            print(f"     judge:    {c.verdict.verdict}: {c.verdict.reason}")
        for p in c.problems:
            print(f"     ! {p.problem}: {p.detail}")
    for q in (run.draft.open_questions if run.draft else []):
        print(f"  open question: {q}")
    if run.error:
        print(f"  ! {run.error}")
    print(f"  grounded_output #{run.output_id}   ${run.cost:.4f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ac", action="append", help="approved AC external ID; repeatable")
    ap.add_argument("--focus", help="what to test, in your own words; applies to every --ac")
    ap.add_argument("--project", default="REFERENCE", help="project key, e.g. DEMO (W8-02)")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="print the packs, call nothing")
    ap.add_argument("--judge-model")
    a = ap.parse_args()
    if a.demo == bool(a.ac):
        ap.error("give --ac or --demo")
    if a.demo and a.project != "REFERENCE":
        ap.error("--demo is a fixed set of reference ACs; use --ac with --project")
    jobs = demo_set() if a.demo else [(ac, a.focus) for ac in a.ac]
    engine, runs = get_engine(), []
    if not a.dry_run:
        print(f"{len(jobs)} AC(s), 2 calls each, at most ${len(jobs) * EST_COST_PER_AC:.2f} (Sonnet drafting)")
    for ac, focus in jobs:
        with engine.connect() as conn:
            try:
                target, domain = load_test_target(conn, ac, a.project)
            except (KeyError, ValueError) as e:
                ap.error(str(e))
            pack = build_test_pack(conn, target, domain, focus=focus)
        print(f"\n=== {target.ac} on {target.requirement} ({target.requirement_title})"
              f"\n  {target.ac_text}" + (f"\n  request: {focus}" if focus else "")
              + "\n  pack: " + ", ".join(pack.chunk_ids))
        if not a.dry_run:
            runs.append(run_tests(target, pack, focus=focus, engine=engine, judge_model=a.judge_model))
            show(runs[-1])
    if runs:
        tests = [c for r in runs for c in r.checked]
        print(f"\n{len(runs)} ACs, {len(tests)} tests | checks "
              f"{dict(Counter(c.check_status for c in tests))} | types "
              f"{dict(Counter(c.test.test_type for c in tests))} | total "
              f"${sum(r.cost for r in runs):.4f}")


if __name__ == "__main__":
    main()
