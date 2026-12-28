"""Projects (W8-09): the loaded projects, and how one of them fits the common model.

The mapping is read from the adapter's own config file, with the reasons written in its
comments, so this page can't say something the loader doesn't do.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import Connection, text

from delivery_assurance.adapters import ADAPTERS
from delivery_assurance.adapters.contract import CANONICAL
from delivery_assurance.readiness import DECISIONS, assess
from delivery_assurance.traceability import run_sql
from delivery_assurance.web import core
from delivery_assurance.web.core import db, last_project, page

router = APIRouter()

# Canonical table -> what one row is, what the app can't tell without the table, and why.
TABLES = {
    "requirements": ("Requirement", "What the project has to do", "no requirements were supplied"),
    "release_scope": ("In scope for a release", "What is in each release", "no release scope was supplied"),
    "test_cases": ("Test", "What was tested", "no tests were supplied"),
    "traceability_links": ("Link from a requirement to a test", "Which tests cover a requirement",
                           "no links were supplied"),
    "test_executions": ("Test run", "Whether the tests pass", "no runs were supplied"),
    "defects": ("Defect", "Which defects are open", "no defects were supplied"),
    "acceptance_criteria": ("Acceptance criterion", "Whether the criteria are clear and tested",
                            "no criteria were supplied"),
    "user_stories": ("User story", "Which story a requirement belongs to", "no stories were supplied"),
    "requirement_changes": ("Change", "What a change affects", "no change list was supplied"),
    "api_endpoints": ("API endpoint", "Which endpoints a change may affect", "no API list was supplied"),
    "document_registry": ("Policy document", "Which document a requirement comes from",
                          "no document list was supplied"),
}
# The same for a date that a supplied table can leave out.
DATES = {("test_executions", "executed_at"): ("Whether a pass is out of date", "its runs have no dates"),
         ("requirement_changes", "requested_date"): ("Whether a pass came before a change",
                                                     "its changes have no dates")}


@dataclass
class Field:
    theirs: str       # their column, or what is made from it
    ours: str
    note: str = ""    # how values change on the way


@dataclass
class Mapped:
    """One canonical table and where its rows come from."""
    table: str
    name: str
    source: str
    fields: list[Field]
    missing: list[str]    # canonical columns the source doesn't fill
    because: list[str]    # the config's comments on this table


def words(column: str) -> str:
    return column.replace("_", " ")


def sentence(note: str) -> str:
    return note[0].upper() + note[1:]


def comments(config: str) -> dict[str, list[str]]:
    """The comments in a config, by the table they stand in or just above. A run of comment
    lines is one note. Decision numbers (D3:) are left out: they mean nothing on a page."""
    notes, pending, table = defaultdict(list), [], ""

    def flush() -> None:
        if pending:
            notes[table].append(sentence(re.sub(r"^D\d+\w?(, D\d+\w?)*: ", "", " ".join(pending))))
            pending.clear()

    for line in config.splitlines():
        if line.startswith("#"):
            pending.append(line.lstrip("# "))
            continue
        if header := re.match(r"\[+tables\.(\w+)", line):
            table = header[1]
        elif line.startswith("["):
            table = ""
        if line.strip():
            flush()
            if inline := re.search(r"""["'\w\]}]\s+# (.+)$""", line):
                notes[table].append(sentence(inline[1]))
    flush()
    return notes


def mapping(adapter) -> list[Mapped]:
    """What the config does, table by table. The reference files need no config: they already
    are the common model."""
    if not hasattr(adapter, "config"):
        return [Mapped(t, TABLES[t][0], f"{t}.csv", [Field(words(c), words(c)) for c in CANONICAL[t]], [], [])
                for t in TABLES]
    config = adapter.config
    because = comments(adapter.config_path.read_text())
    found = []
    for table in TABLES:
        spec = config["tables"].get(table)
        if spec is None:
            continue
        values = spec.get("values", {})

        def changed(column: str) -> str:
            return ", ".join(f"{a} becomes {b}" for a, b in values.get(column, {}).items() if a != b)

        joins = {j["as"]: config["files"][j["file"]] for j in spec.get("join", [])}

        def theirs(source: str) -> str:
            alias, dot, column = source.partition(".")
            return f"{column} (in {joins[alias]})" if dot and alias in joins else source

        source = config["files"][spec["from"]]
        if where := spec.get("where"):
            source += ", where " + " and ".join(f"{k} is {v}" for k, v in where.items())
        if "explode" in spec:
            source += f", one for each entry in {spec['explode']}"
        if "distinct" in spec:
            source += ", one for each " + " and ".join(spec["distinct"])
        fields = [Field(theirs(s), words(c), changed(c)) for c, s in spec.get("columns", {}).items()]
        fields += [Field(t, words(c), "Made from their fields") for c, t in spec.get("templates", {}).items()]
        fields += [Field("", words(c), f"Always {v}") for c, v in spec.get("constants", {}).items()]
        filled = {*spec.get("columns", {}), *spec.get("templates", {}), *spec.get("constants", {})}
        found.append(Mapped(table, TABLES[table][0], source, fields,
                            [words(c) for c in CANONICAL[table] if c not in filled], because.get(table, [])))
    return found


def cannot_tell(tables: list[Mapped]) -> list[tuple[str, str]]:
    """What the source leaves out, as (what the app can't say, why)."""
    supplied = {m.table: m.missing for m in tables}
    gaps = [(what, why) for t, (_, what, why) in TABLES.items() if t not in supplied]
    return [DATES[key] for key in DATES if words(key[1]) in supplied.get(key[0], [])] + gaps


def loaded(conn: Connection) -> list[dict]:
    """Every project with its counts, its files and its releases by decision, worst first."""
    rows = [dict(r) for r in conn.execute(text("""
        SELECT p.key,
               (SELECT count(*) FROM requirement x WHERE x.project_id = p.id) AS requirements,
               (SELECT count(*) FROM test_case x WHERE x.project_id = p.id) AS tests,
               (SELECT count(*) FROM test_execution x WHERE x.project_id = p.id) AS runs,
               (SELECT count(*) FROM defect x WHERE x.project_id = p.id) AS defects,
               (SELECT array_agg(f.path ORDER BY f.path) FROM source_file f
                WHERE f.ingestion_run_id = (SELECT max(i.id) FROM ingestion_run i WHERE i.project_id = p.id)) AS files
        FROM project p ORDER BY p.id""")).mappings()]
    for row in rows:
        decided = defaultdict(list)
        for release in run_sql(conn, "releases", project=row["key"]):
            decided[assess(conn, release["release"], row["key"]).decision].append(release["release"])
        row["decisions"] = [(d, decided[d]) for d in DECISIONS if decided[d]]
        row["files"] = [Path(f).name for f in row["files"] or []]
    return rows


def warnings(conn: Connection, project: str) -> list[dict]:
    """The data-quality issues of the project's last load, by check, with one example each."""
    return [dict(r) for r in conn.execute(text("""
        SELECT q.severity, q.check_name, q.table_name, count(*) AS rows, min(q.message) AS message,
               (array_agg(q.external_id ORDER BY q.source_row))[1:3] AS examples
        FROM dq_issue q
        WHERE q.ingestion_run_id = (SELECT max(i.id) FROM ingestion_run i JOIN project p ON p.id = i.project_id
                                    WHERE p.key = :project)
        GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"""), {"project": project}).mappings()]


@router.get("/projects", response_class=HTMLResponse)
def projects_page(request: Request, project: str = "", conn: Connection = Depends(db)):
    """The projects, then one project's mapping, gaps and data-quality warnings."""
    names, here = core.projects(conn), last_project(request, conn)
    shown = names[project if project in names else here]
    adapter = next((a for a in ADAPTERS if a.key == shown.key), None)
    tables = mapping(adapter) if adapter else []
    return page(request, "projects.html", conn, project=here, rows=loaded(conn), names=names, shown=shown,
                config=getattr(adapter, "config_path", None), tables=tables, gaps=cannot_tell(tables),
                unread=adapter.unmapped_files() if hasattr(adapter, "unmapped_files") else [],
                warnings=warnings(conn, shown.key))
