"""Each readiness rule in words, and what the rules say about one record. Display only: the SQL decides."""

from dataclasses import dataclass

from sqlalchemy import Connection

from delivery_assurance.readiness import CRITERIA_RULE, IMPACT_ORDER, Readiness, assess
from delivery_assurance.traceability import SQL_DIR, run_sql
from delivery_assurance.web.core import PROJECT


@dataclass(frozen=True)
class Rule:
    """How one readiness rule is shown. Display only: the SQL decides."""
    impact: str
    sql: str      # its query under sql/, without .sql; "" when the rule isn't a query
    title: str    # plain-English name for the rule
    check: str    # what must be true for it to pass


RULES = {
    "NO_SCOPE": Rule("REVIEW_REQUIRED", "readiness/no_scope", "Nothing in scope",
                     "The release has at least one requirement in scope"),
    "OPEN_S1_DEFECT": Rule("BLOCKED", "readiness/open_defects", "Open S1 defect",
                           "No requirement in scope has an open S1 (critical) defect"),
    "OPEN_S2_DEFECT": Rule("BLOCKED", "readiness/open_defects", "Open S2 defect",
                           "No requirement in scope has an open S2 (high) defect without a documented risk acceptance"),
    "UNCOVERED_P0": Rule("BLOCKED", "readiness/uncovered", "Missing active test (P0)",
                         "Every P0 requirement has an active test, or a recorded risk acceptance"),
    "UNCOVERED_RELEASE_BLOCKING": Rule("BLOCKED", "readiness/uncovered", "Missing active test (release-blocking)",
                                       "Every release-blocking requirement has an active test"),
    "UNCOVERED_P1": Rule("REVIEW_REQUIRED", "readiness/uncovered", "Missing active test (P1)",
                         "Every other P1 requirement has an active test"),
    "CRITERION_NOT_TESTED": Rule("REVIEW_REQUIRED", "readiness/untested_criteria", "Criterion without a test",
                                 "Every approved criterion of a P0 or P1 requirement has an active test"),
    "LATEST_RUN_FAIL": Rule("REVIEW_REQUIRED", "readiness/latest_runs", "Latest test run failed",
                            "No P0 or P1 test failed its latest run in this release"),
    "LATEST_RUN_BLOCKED": Rule("REVIEW_REQUIRED", "readiness/latest_runs", "Latest test run blocked",
                               "No P0 or P1 test was blocked in its latest run in this release"),
    "LATEST_RUN_NOT_RUN": Rule("REVIEW_REQUIRED", "readiness/latest_runs", "Test not run in this release",
                               "Every P0 and P1 test has been run in this release"),
    "STALE_TEST": Rule("REVIEW_REQUIRED", "impact/stale_tests", "Passing test may be out of date",
                        "Every P0 and P1 test's last pass is known to follow its requirement's current version and agreed changes"),
    "OPEN_MINOR_DEFECT": Rule("INFO", "readiness/open_defects", "Open minor defect",
                              "No requirement in scope has an open S3 or S4 defect"),
    "UNCLEAR_CRITERIA": Rule("INFO", "", "Unclear acceptance criteria",
                             "Every rated criterion in scope can be tested as written. An AI model rated them, so this never affects the decision"),
}


def rule_results(result: Readiness, project: str = PROJECT) -> list[dict]:
    """Every rule with the rows it returned. All of them ran, so no rows means it passed.
    The first evidence ID is the row the rule is about: a defect, a requirement or a test."""
    rows = {name: [r["evidence"][0] for r in result.reasons if r["rule"] == name] for name in RULES}
    # A rule's outcome is the worst impact it gave: all of its rows accepted reads "Risk accepted".
    worst = {name: min((r["impact"] for r in result.reasons if r["rule"] == name),
                       key=IMPACT_ORDER.index, default="PASS") for name in RULES}
    if worst["UNCLEAR_CRITERIA"] == "PASS" and result.unrated:   # not looked at isn't clear
        worst["UNCLEAR_CRITERIA"] = "NOT_RATED"
    return [{"name": name, "rule": rule, "rows": list(dict.fromkeys(rows[name])), "outcome": worst[name]}
            for name, rule in RULES.items()
            if name != "CRITERION_NOT_TESTED" or project in CRITERIA_RULE]   # not run isn't passed


def reasons_naming(conn: Connection, item: str, project: str) -> list[dict]:
    """Every readiness reason, in any release, about this item or with it as evidence."""
    results = [assess(conn, row["release"], project)
               for row in run_sql(conn, "releases", project=project)]
    return [{**reason, "release": result.release, "decision": result.decision}
            for result in results for reason in result.reasons
            if item == reason["requirement"] or item in reason["evidence"]]


def query_of(rule: str) -> dict | None:
    """The rule's SQL, if it is a query."""
    if not (file := RULES[rule].sql):
        return None
    return {"file": f"sql/{file}.sql", "text": (SQL_DIR / f"{file}.sql").read_text()}
