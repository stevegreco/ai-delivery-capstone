"""Generate candidate ACs from the command line (W5-02).

    uv run gen-ac --ac AC-0044            # one AC
    uv run gen-ac --demo                  # the demo set below
    uv run gen-ac --demo --judge-model claude-sonnet-5-5

Each AC costs 2 + n paid calls: generate, judge, and one classifier call per
candidate that passes the deterministic checks (n <= 3). About $0.04-0.08 per AC
on Opus; --demo (9 ACs) is well under $1. Candidates are stored in ac_candidate
as DRAFT; nothing becomes an acceptance criterion here (that is W5-04).
"""

import argparse
from collections import Counter

from delivery_assurance.ac_generation import Generation, load_target, run_one
from delivery_assurance.db import get_engine
from delivery_assurance.grounding import build_pack

# D1: the five AMBIGUITY goldens (G-017..G-021, "fast and user friendly"), plus
# one AC per other template the W3 classifier rated non-TESTABLE.
DEMO = [
    "AC-0044", "AC-0066", "AC-0077", "AC-0132", "AC-0220",  # G-017..G-021
    "AC-0042",  # "Given valid preconditions ... the requested business outcome is completed"
    "AC-0043",  # "When a dependent service returns a transient error ... handles the failure"
    "AC-0045",  # "The audit event contains ... sufficient for delivery assurance evidence"
    "AC-0052",  # "The user receives a stable result code and an actionable message"
]


def show(g: Generation) -> None:
    t = g.target
    print(f"\n=== {t.ac} ({t.ac_status}) on {t.requirement}: {t.ac_text}")
    print("Pack: " + ", ".join(f"[{n}] {c}" for n, c in enumerate(g.pack.chunk_ids, 1)))
    for i, r in enumerate(g.rated, start=1):
        cites = ", ".join(f"[{n}]" for n in r.candidate.cites) or "no citation"
        print(f"  {i}. {r.candidate.text}  ({cites})")
        line = f"     check {r.check_status}"
        if r.verdict:
            line += f" | judge {r.verdict.verdict}: {r.verdict.reason}"
        if r.quality:
            line += f" | classifier {r.quality.label}"
        print(line)
        for p in r.problems:
            print(f"     ! {p.problem}: {p.detail}")
        if r.quality and r.quality.label != "TESTABLE":
            print(f"     classifier reasons: {' '.join(r.quality.reasons)}")
        if r.classifier_error:
            print(f"     ! classifier {r.classifier_error}")
    for q in (g.draft.open_questions if g.draft else []):
        print(f"  open question: {q}")
    if g.error:
        print(f"  ! {g.error}")
    cited = sorted({c.split("§")[0].split("-T")[0] for r in g.rated
                    for c in [g.pack.hit(n).chunk_id for n in r.candidate.cites if g.pack.has(n)]})
    print(f"grounded_output #{g.output_id}   cited docs {', '.join(cited) or '-'}   ${g.cost:.4f}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ac", action="append", help="AC external ID; repeatable")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--k", type=int, default=6)
    ap.add_argument("--judge-model")
    a = ap.parse_args()
    acs = DEMO if a.demo else a.ac
    if not acs:
        ap.error("give --ac or --demo")
    engine = get_engine()
    runs = []
    for ac in acs:
        with engine.connect() as conn:
            target = load_target(conn, ac)
            pack = build_pack(conn, target.query, k=a.k)
        g = run_one(target, pack, engine=engine, judge_model=a.judge_model)
        show(g)
        runs.append(g)
    checks = Counter(r.check_status for g in runs for r in g.rated)
    labels = Counter(r.quality.label for g in runs for r in g.rated if r.quality)
    ok_testable = sum(1 for g in runs if any(r.check_status == "OK" and r.quality
                                              and r.quality.label == "TESTABLE" for r in g.rated))
    print(f"\n{len(runs)} ACs, {sum(checks.values())} candidates | checks {dict(checks)} | "
          f"classifier {dict(labels)}")
    print(f"ACs with at least one OK + TESTABLE candidate: {ok_testable}/{len(runs)} | "
          f"total ${sum(g.cost for g in runs):.4f}")


if __name__ == "__main__":
    main()
