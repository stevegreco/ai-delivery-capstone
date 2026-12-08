"""Golden scenarios (W3-04): load the 30 scenarios and define what a system answer looks like.

The CSV in developer_aid/ is the oracle. Each scenario says what the system should
conclude (expected_decision_state) and, for some, which requirement and document IDs
it should name. A scorer (golden_scorers.py) produces an Answer in the golden's own
vocabulary; the runner (eval_golden.py) compares the two.
"""

import csv
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).parents[2]
GOLDEN_CSV = (ROOT / "Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset"
              / "developer_aid" / "golden_delivery_assurance_scenarios.csv")


def id_list(cell: str) -> frozenset[str]:
    """'DOC-01,DOC-02' -> {'DOC-01', 'DOC-02'}; '' -> empty set."""
    return frozenset(x.strip() for x in cell.split(",") if x.strip())


@dataclass(frozen=True)
class Scenario:
    id: str
    category: str
    request: str
    expected_analysis: str
    expected_action: str
    expected_state: str
    expected_requirements: frozenset[str]
    expected_documents: frozenset[str]

    def first_id(self, prefix: str) -> str | None:
        """The first ID like REQ-013 / AC-0044 / DEF-0001 named in the request text."""
        m = re.search(rf"\b{prefix}-\d+\b", self.request)
        return m.group(0) if m else None


@dataclass
class Answer:
    """What the system concluded for one scenario, mapped to the golden's vocabulary (D3).

    requirements / documents are None when the scorer doesn't produce that kind of ID,
    so the runner knows not to score it (D2). An empty set means "produced, found none".
    """
    state: str
    requirements: frozenset[str] | None = None
    documents: frozenset[str] | None = None
    detail: str = ""                          # one line of evidence for the scorecard
    reference: str = ""                       # e.g. the manual baseline, shown not scored (D5)
    cost_usd: Decimal = Decimal(0)
    notes: list[str] = field(default_factory=list)


def load_scenarios(path: Path = GOLDEN_CSV) -> list[Scenario]:
    with path.open(newline="") as f:
        return [Scenario(id=r["scenario_id"], category=r["category"],
                         request=r["user_request_or_task"],
                         expected_analysis=r["expected_analysis"],
                         expected_action=r["expected_test_or_trace_action"],
                         expected_state=r["expected_decision_state"],
                         expected_requirements=id_list(r["expected_requirement_ids"]),
                         expected_documents=id_list(r["expected_document_ids"]))
                for r in csv.DictReader(f)]
