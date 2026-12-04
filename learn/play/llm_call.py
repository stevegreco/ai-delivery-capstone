"""LLM-call playground: read the call log, redo the cost arithmetic, see the
prompt hash at work, and check the provider seam. Free unless you pass --live.

    uv run python learn/play/llm_call.py                       # log, cost and seam (no API call)
    uv run python learn/play/llm_call.py --hash "Prompt A" "Prompt B"
    uv run python learn/play/llm_call.py --live "Say hello in five words."   # ONE real call, < $0.01

--live sends one request through the project's own complete() on Sonnet 5.5 at
low effort, and writes one llm_call row like any other call.
"""

import argparse
import ast
from pathlib import Path

from sqlalchemy import text

from delivery_assurance.db import get_engine
from delivery_assurance.llm import complete
from delivery_assurance.llm.claude import PRICES_PER_MTOK, estimate_cost
from delivery_assurance.llm.usage import prompt_hash

SRC = Path(__file__).parents[2] / "src" / "delivery_assurance"


def show_log(conn) -> None:
    rows = conn.execute(text("""SELECT id, called_at::date AS day, model, effort, prompt_version,
        input_tokens, output_tokens, latency_ms, cost_usd, stop_reason, left(prompt_hash, 12) AS hash
        FROM llm_call ORDER BY id DESC LIMIT 5""")).mappings().all()
    print(f"\nLast {len(rows)} logged call(s), newest first:\n")
    for r in rows:
        print(f"  #{r['id']} {r['day']}  {r['prompt_version']}  {r['model']} effort={r['effort']}")
        print(f"      {r['input_tokens']} in + {r['output_tokens']} out tokens, {r['latency_ms']} ms,"
              f" ${r['cost_usd']}, stop={r['stop_reason']}, prompt hash {r['hash']}…")
    if rows:
        r = rows[0]
        print(f"\nCost of #{r['id']} on each priced model (same tokens):")
        for model, (pin, pout, _, _) in PRICES_PER_MTOK.items():
            one = estimate_cost(model, r["input_tokens"], r["output_tokens"], 0, 0)
            print(f"  {model:<18} {r['input_tokens']} x ${pin}/M + {r['output_tokens']} x ${pout}/M"
                  f" = ${one:.6f}   x 1,000 calls = ${one * 1000:.2f}")


def show_seam() -> None:
    importers = []
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            if any(n.split(".")[0] == "anthropic" for n in names):
                importers.append(path.relative_to(SRC).as_posix())
    total = len(list(SRC.rglob("*.py")))
    print(f"\nModules importing the provider SDK `anthropic`: {sorted(set(importers))}"
          f" (of {total} modules)\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hash", nargs="+", metavar="PROMPT")
    ap.add_argument("--live", metavar="QUESTION")
    a = ap.parse_args()
    if a.hash:
        print()
        for p in a.hash:
            print(f"  {prompt_hash(p)[:16]}…  {p!r}")
        print()
        return
    if a.live:
        r = complete("lesson-playground@v1", "Answer in one short sentence.", a.live,
                     model="claude-sonnet-5-5", effort="low", max_tokens=2000)
        print(f"\n  {r.text}\n\n  {r.model}, {r.input_tokens} in + {r.output_tokens} out tokens,"
              f" {r.latency_ms} ms, ${r.cost_usd}, logged as llm_call #{r.call_id}\n")
        return
    with get_engine().connect() as conn:
        show_log(conn)
    show_seam()


if __name__ == "__main__":
    main()
