"""Compare keyword, vector and hybrid search: `uv run eval-retrieval` (W4-03).

Ten golden scenarios that name the documents a good answer draws on. For each
query and method, take the top-k chunks, collect their document IDs, and
measure document-level recall@k = expected docs found / expected docs.

Search runs with the default version filter (W4-04), so archived DOC-98 is
removed from the expected set: G-003 and G-029 list it because the answer
must *mention* that it is superseded, not because it should be retrieved.

Writes eval/results/retrieval-recall.md and prints the same table.
"""

import csv
from pathlib import Path

from sqlalchemy import text

from delivery_assurance.db import get_engine
from delivery_assurance.retrieval import METHODS

ROOT = Path(__file__).parents[2]
GOLDEN = (ROOT / "Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset"
          / "developer_aid" / "golden_delivery_assurance_scenarios.csv")
OUT = ROOT / "eval" / "results" / "retrieval-recall.md"
SCENARIOS = ["G-003", "G-004", "G-005", "G-006", "G-007", "G-008", "G-009",
             "G-027", "G-028", "G-029"]
KS = (3, 5)


def load_queries(conn) -> list[tuple[str, str, set[str]]]:
    current = set(conn.execute(text(
        "SELECT external_id FROM source_document WHERE status = 'CURRENT'")).scalars())
    with GOLDEN.open() as f:
        rows = {r["scenario_id"]: r for r in csv.DictReader(f)}
    return [(sid, rows[sid]["user_request_or_task"],
             set(rows[sid]["expected_document_ids"].split(",")) & current) for sid in SCENARIOS]


def recall(found: list[str], expected: set[str]) -> float:
    return len(expected & set(found)) / len(expected)


def collect(conn) -> tuple[list, dict]:
    """Queries with their expected docs, and each method's top documents per query."""
    queries = load_queries(conn)
    found = {(sid, m): [h.document_id for h in fn(conn, q, k=max(KS))]
             for sid, q, _ in queries for m, fn in METHODS.items()}
    return queries, found


def mean_recall(queries: list, found: dict, method: str, k: int) -> float:
    return sum(recall(found[sid, method][:k], exp) for sid, _, exp in queries) / len(queries)


def run() -> str:
    with get_engine().connect() as conn:
        queries, found = collect(conn)
    lines = ["# Retrieval recall@k (W4-03)", "",
             "Document-level recall over 10 golden scenarios, current documents only.", "",
             "| Method | " + " | ".join(f"recall@{k}" for k in KS) + " |",
             "|---|" + "---|" * len(KS)]
    for m in METHODS:
        means = [mean_recall(queries, found, m, k) for k in KS]
        lines.append(f"| {m} | " + " | ".join(f"{v:.2f}" for v in means) + " |")
    lines += ["", "## Per scenario (recall@5)", "",
              "| Scenario | Expected | " + " | ".join(METHODS) + " |",
              "|---|---|" + "---|" * len(METHODS)]
    for sid, _, exp in queries:
        cells = []
        for m in METHODS:
            top = found[sid, m][:5]
            missed = sorted(exp - set(top))
            cells.append(f"{recall(top, exp):.2f}" + (f" (missed {', '.join(missed)})" if missed else ""))
        lines.append(f"| {sid} | {', '.join(sorted(exp))} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    md = run()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(md)
    print(md)
    print(f"Written to {OUT.relative_to(ROOT)}")
