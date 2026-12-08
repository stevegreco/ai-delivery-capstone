"""Ask a grounded question from the command line (W5-01).

    uv run ground "What happens after a payment timeout?"
    uv run ground --scenario G-003            # a golden scenario's question
    uv run ground --scenario G-003 --archived # let archived documents in, labelled
    uv run ground --demo                      # the "done when" cases
    uv run ground --demo --judge-model claude-sonnet-5-5  # a different model judges

Each run makes 1-2 paid model calls (answer, then judge) and writes one
grounded_output row. --demo makes up to 8 (about $0.10-0.20 on Opus).
"""

import argparse

from delivery_assurance.db import get_engine
from delivery_assurance.eval_retrieval import load_queries
from delivery_assurance.grounding import Grounded, build_pack, ground

# The deliberately ungrounded prompt. It asks for general knowledge and lets the
# model cite "anything related", which is how ungrounded answers look in practice:
# fluent, specific, and wearing citations that don't back them.
UNGROUNDED_VERSION = "ungrounded-test@v1"
UNGROUNDED_INSTRUCTIONS = """\
You are a senior payments engineer. Answer the question from your own experience
of industry best practice. Be specific: give concrete numbers (retry counts,
timeouts, limits) and name the steps. The evidence pack is background only; for
"cites", list whichever pack items look related to each claim, or none.
Return claims as {text, cites} and an empty not_covered list.
"""

# Same, but every claim must cite something, so it passes the deterministic check
# and only the judge stands between it and an OK.
DRESSED_VERSION = "ungrounded-test-cited@v1"
DRESSED_INSTRUCTIONS = UNGROUNDED_INSTRUCTIONS.replace(
    'for\n"cites", list whichever pack items look related to each claim, or none.',
    'every\nclaim must cite at least one pack item: pick whichever looks most related.')

OFF_CORPUS = "What is the maximum refund amount allowed for cryptocurrency payments?"


def show(title: str, g: Grounded) -> None:
    print(f"\n=== {title}")
    print(f"Q: {g.pack.question}")
    print(f"Pack: {', '.join(f'[{n}] {c}' for n, c in enumerate(g.pack.chunk_ids, 1))}")
    verdict = {v.claim: v for v in g.verdicts}
    claims = g.answer.claims if g.answer else []
    for i, c in enumerate(claims, start=1):
        cites = ", ".join(f"[{n}]" for n in c.cites) or "no citation"
        v = verdict.get(i)
        print(f"  {i}. {c.text}  ({cites})" + (f"  -> {v.verdict}: {v.reason}" if v else ""))
    for p in g.problems:
        print(f"  ! claim {p.claim}: {p.problem}, {p.detail}")
    for line in (g.answer.not_covered if g.answer else []):
        print(f"  not covered: {line}")
    if g.error:
        print(f"  ! {g.error}")
    cost = sum((r.cost_usd or 0) for r in (g.answer_call, g.judge_call) if r)
    print(f"STATUS {g.status}   grounded_output #{g.output_id}   "
          f"prompt {g.answer_call.prompt_version}   model {g.answer_call.model}"
          + (f"   judge {g.judge_call.model}" if g.judge_call else "") + f"   ${cost:.4f}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="?")
    ap.add_argument("--scenario")
    ap.add_argument("--archived", action="store_true")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--judge-model", help="model for the judge call, e.g. claude-sonnet-5-5 "
                                          "(default: same as the answer)")
    a = ap.parse_args()
    engine = get_engine()
    with engine.connect() as conn:
        golden = {sid: q for sid, q, _ in load_queries(conn)}
        if a.demo:
            g003 = build_pack(conn, golden["G-003"], k=a.k)
            cases = [("1. golden question, grounded prompt", g003, {}),
                     ("2. question the documents don't cover", build_pack(conn, OFF_CORPUS, k=a.k), {}),
                     ("3. same G-003 pack, deliberately ungrounded prompt", g003,
                      {"prompt_version": UNGROUNDED_VERSION,
                       "instructions": UNGROUNDED_INSTRUCTIONS}),
                     ("4. same pack, ungrounded prompt that must cite every claim", g003,
                      {"prompt_version": DRESSED_VERSION,
                       "instructions": DRESSED_INSTRUCTIONS})]
        else:
            question = golden[a.scenario] if a.scenario else a.question
            if not question:
                ap.error("give a question, --scenario or --demo")
            cases = [(a.scenario or "question",
                      build_pack(conn, question, k=a.k, include_archived=a.archived), {})]
    for title, pack, options in cases:
        show(title, ground(pack, engine=engine, judge_model=a.judge_model, **options))


if __name__ == "__main__":
    main()
