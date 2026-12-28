"""The mock test runner (W8-04): the contract's tools as plain Python functions.

The contract (api/mock_test_runner_contract.json) names six tools and their risk, and says
nothing about where a result comes from. Decisions (ADR 0013):
  D2 a run REPLAYS the recorded run with the same test, environment and build. Nothing is
     invented: every result cites the EX- row it came from, and no match means no evidence.
     Runs are kept in agent_execution, labelled MOCK. The readiness rules never read it.
  D3 a write needs an approval row for exactly these arguments, used once. The runner checks
     that itself, so a mistake in the agent loop can't skip the gate.
  D4 only an ACTIVE and AUTOMATED test, linked to the requirement the person named, can run.

No LLM here, and no knowledge of one.
"""

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import CheckConstraint, Connection, DateTime, ForeignKey, Text, func, insert, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from delivery_assurance.llm.usage import UsageBase
from delivery_assurance.traceability import run_sql

ROOT = Path(__file__).parents[2]
CONTRACT = (ROOT / "Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset" / "api"
            / "mock_test_runner_contract.json")


class RunnerError(ValueError):
    """The runner refuses a call. The message goes back to whoever asked."""


@dataclass(frozen=True)
class ContractTool:
    name: str
    risk: str
    parameters: tuple[str, ...]
    requires_confirmation: bool

    @property
    def needs_approval(self) -> bool:
        """D3: stricter than the contract, never looser. Everything but a plain READ stops for a
        person, so a risk level we have never seen stops too."""
        return self.risk != "READ" or self.requires_confirmation


def load_contract(path: Path = CONTRACT) -> dict[str, ContractTool]:
    return {t["name"]: ContractTool(t["name"], t.get("risk", "UNKNOWN"), tuple(t["parameters"]),
                                    t.get("requires_confirmation", False))
            for t in json.loads(path.read_text())["tools"]}


# On UsageBase, like the other records of what people and models did: rebuild-db never drops them.
class AgentRun(UsageBase):
    """One request to the agent: what it was asked, every step it took, how it ended."""
    __tablename__ = "agent_run"
    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    project: Mapped[str] = mapped_column(Text)
    requirement: Mapped[str] = mapped_column(Text)        # external IDs, so a data reload keeps them
    environment: Mapped[str] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)       # NULL: stopped before any model call
    prompt_version: Mapped[str] = mapped_column(Text)
    trace_id: Mapped[str | None] = mapped_column(Text)    # its llm_call rows
    state: Mapped[str | None] = mapped_column(Text)       # NULL: a run from before RUNNING was stored, never finished
    detail: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)     # the model's text, even when withheld
    # [{tool, arguments, reason, ok, result}], and for a proposed run its test_title and warnings
    steps: Mapped[list | None] = mapped_column(JSONB)


class AgentApproval(UsageBase):
    """A person's answer to one proposed write: this tool, these exact arguments."""
    __tablename__ = "agent_approval"
    __table_args__ = (
        CheckConstraint("decision IN ('APPROVED', 'REJECTED')", name="decision"),
        CheckConstraint("btrim(decided_by) <> ''", name="has_person"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    agent_run_id: Mapped[int] = mapped_column(ForeignKey("agent_run.id"))
    tool: Mapped[str] = mapped_column(Text)
    risk: Mapped[str] = mapped_column(Text)
    arguments: Mapped[dict] = mapped_column(JSONB)
    decision: Mapped[str] = mapped_column(Text)
    decided_by: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)


class AgentExecution(UsageBase):
    """One mock run. Never read by the readiness rules: a replay tested nothing."""
    __tablename__ = "agent_execution"
    __table_args__ = (CheckConstraint("label = 'MOCK'", name="label"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # UNIQUE is what makes an approval single use, whatever the calling code does.
    approval_id: Mapped[int] = mapped_column(ForeignKey("agent_approval.id"), unique=True)
    label: Mapped[str] = mapped_column(Text, server_default="MOCK")
    project: Mapped[str] = mapped_column(Text)
    test_case: Mapped[str] = mapped_column(Text)
    environment: Mapped[str] = mapped_column(Text)
    build_id: Mapped[str] = mapped_column(Text)
    replay_of: Mapped[str | None] = mapped_column(Text)   # the EX- row; NULL: nothing recorded
    outcome: Mapped[str | None] = mapped_column(Text)     # copied from that row
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None]
    evidence_uri: Mapped[str | None] = mapped_column(Text)


TABLES = [AgentRun.__table__, AgentApproval.__table__, AgentExecution.__table__]


def ensure_tables(conn: Connection) -> None:
    UsageBase.metadata.create_all(conn, tables=TABLES, checkfirst=True)


def why_not_eligible(test: dict) -> str | None:
    """D4: None when the agent may run this test, else the reason."""
    if test["status"] != "ACTIVE":
        return f"status is {test['status']}, not ACTIVE"
    if test["automation_status"] != "AUTOMATED":
        return f"automation status is {test['automation_status'] or 'not given'}, not AUTOMATED"
    return None


def execution_id(row_id: int) -> str:
    return f"AX-{row_id}"


@dataclass(frozen=True)
class MockRunner:
    """The runner for one request: the person named the requirement and the environment."""
    conn: Connection
    requirement: str
    environment: str = "QA"
    project: str = "REFERENCE"

    # --- READ tools ---

    def get_requirement_trace(self, requirement_id: str) -> dict:
        """The tests linked to the requirement, and the builds each was run on, with dates. It
        leaves out the outcomes: a model that saw them could pick a build that passed."""
        if requirement_id != self.requirement:
            raise RunnerError(f"this request is about {self.requirement}, not {requirement_id}")
        rows = run_sql(self.conn, "agent/requirement_tests", requirement=requirement_id,
                       environment=self.environment, project=self.project)
        if not rows:
            raise RunnerError(f"no requirement {requirement_id} in project {self.project}")
        return {"requirement_id": requirement_id, "title": rows[0]["requirement_title"],
                "priority": rows[0]["priority"], "environment": self.environment,
                "tests": [{"test_case_id": r["test"], "title": r["title"], "test_type": r["test_type"],
                           "eligible": why_not_eligible(r) is None, "not_eligible_because": why_not_eligible(r),
                           "builds": r["builds"]} for r in rows if r["test"]]}

    def get_test_case(self, test_case_id: str) -> dict:
        row = self.conn.execute(text("""
            SELECT t.external_id AS test_case_id, t.title, t.test_type, t.preconditions, t.steps,
                   t.expected_result, t.status, t.automation_status
            FROM test_case t JOIN project p ON p.id = t.project_id AND p.key = :project
            WHERE t.external_id = :test"""),
            {"project": self.project, "test": test_case_id}).mappings().first()
        if row is None:
            raise RunnerError(f"no test case {test_case_id} in project {self.project}")
        return dict(row)

    def get_execution_result(self, execution_id: str) -> dict:
        # At most 9 digits, so the number always fits the integer id.
        match = re.fullmatch(r"AX-([1-9][0-9]{0,8})", execution_id)
        row = self.conn.execute(select(AgentExecution).where(
            AgentExecution.id == int(match[1]), AgentExecution.project == self.project)
            ).mappings().first() if match else None
        if row is None:
            raise RunnerError(f"no execution {execution_id}")
        return {"execution_id": execution_id, "label": row["label"],
                "test_case_id": row["test_case"], "environment": row["environment"],
                "build_id": row["build_id"], "outcome": row["outcome"],
                "replay_of": row["replay_of"], "duration_seconds": row["duration_seconds"],
                "recorded_at": row["recorded_at"].isoformat() if row["recorded_at"] else None,
                "evidence_uri": row["evidence_uri"]}

    # --- WRITE_LOW ---

    def check_run(self, test_case_id: str, environment: str, build_id: str) -> None:
        """Raise unless this run could be allowed. Called before a person is asked (D4), and again
        by run_test_case."""
        if environment != self.environment:
            raise RunnerError(f"this request is for {self.environment}, not {environment}")
        if not build_id.strip():
            raise RunnerError("a build_id is required")
        reason = why_not_eligible(self.get_test_case(test_case_id))
        if reason:
            raise RunnerError(f"{test_case_id} can't be run: {reason}")
        linked = {t["test_case_id"] for t in self.get_requirement_trace(self.requirement)["tests"]}
        if test_case_id not in linked:
            raise RunnerError(f"{test_case_id} is not linked to {self.requirement}")

    def run_test_case(self, test_case_id: str, environment: str, build_id: str, *,
                      approval_id: int) -> dict:
        """Replay the recorded run, if this exact run was approved and not run yet."""
        self.check_run(test_case_id, environment, build_id)
        wanted = {"test_case_id": test_case_id, "environment": environment, "build_id": build_id}
        # FOR UPDATE: two callers holding the same approval take turns, and the second is refused.
        approval = self.conn.execute(select(AgentApproval).where(AgentApproval.id == approval_id)
                                     .with_for_update()).mappings().first()
        if (approval is None or approval["decision"] != "APPROVED"
                or approval["tool"] != "run_test_case" or approval["arguments"] != wanted):
            raise RunnerError("no approval for exactly this run")
        asked = self.conn.execute(select(AgentRun).where(
            AgentRun.id == approval["agent_run_id"])).mappings().one()
        if (asked["project"], asked["requirement"], asked["environment"]) != (
                self.project, self.requirement, self.environment):
            raise RunnerError("no approval for exactly this run: it was given for another request")
        if self.conn.execute(select(AgentExecution.id).where(
                AgentExecution.approval_id == approval_id)).first():
            raise RunnerError(f"approval {approval_id} was already used")
        recorded = run_sql(self.conn, "agent/recorded_run", test=test_case_id, build=build_id,
                           environment=environment, project=self.project)
        new = self.conn.execute(insert(AgentExecution).values(
            approval_id=approval_id, project=self.project, test_case=test_case_id,
            environment=environment, build_id=build_id, **(recorded[0] if recorded else {})
            ).returning(AgentExecution.id)).scalar_one()
        return {"execution_id": execution_id(new), "status": "SUBMITTED"}
