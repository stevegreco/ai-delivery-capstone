"""A config-driven adapter for sources made of tables: CSV and xlsx files (W7-02).

All of a project's mapping lives in its TOML file (ADR 0011 decision 5), not here. For each
canonical table the config names:

    from       the file whose rows become this table's rows (one staging row per source row)
    where      keep only rows whose columns equal these values
    join       many-to-one lookups into other files: [[tables.<t>.join]] with
               as, file, on (column here), key (column there), where, required.
               required = true drops a row with no match; false keeps it with blanks
    columns    canonical column = source column ("Issue Key", or "alias.Column" for a join)
    constants  canonical column = fixed value
    templates  canonical column = "TL-{Test ID}" (filled from the source row)
    values     canonical column = { source value = model value }; a value with no entry is
               left as it is, so the invalid_enum check reports it
    extra      more columns to keep in staging (and so in source_payload), named freely

Each staging row keeps the file and line of its `from` row, so source_row is that file's
row number (1 = first data row). Canonical tables the config doesn't name are created
empty: the source doesn't supply them.
"""

import tomllib
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from delivery_assurance.adapters.contract import (CANONICAL, Staged, add_source_file,
                                                  write_staging)
from delivery_assurance.staging import REPO_ROOT, read_csv

IGNORED_FILES = {"README.md"}  # notes for people, not data


def read_xlsx(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """The first sheet as text rows keyed by its header row. Empty cells become ''."""
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = [["" if v is None else str(v) for v in row]
                for row in wb.worksheets[0].iter_rows(values_only=True)]
    finally:
        wb.close()
    header, data = rows[0], [r for r in rows[1:] if any(r)]
    return header, [dict(zip(header, r)) for r in data]


def read_table(path: Path) -> list[dict[str, str]]:
    if path.suffix == ".csv":
        return read_csv(path)[1]
    if path.suffix == ".xlsx":
        return read_xlsx(path)[1]
    raise ValueError(f"{path.name}: the tabular adapter reads .csv and .xlsx only")


def matches(row: dict[str, str], where: dict[str, str]) -> bool:
    return all(row.get(column) == value for column, value in where.items())


class TabularAdapter:
    kind = "tabular"

    def __init__(self, config_path: Path):
        self.config = tomllib.loads(config_path.read_text(encoding="utf-8"))
        project = self.config["project"]
        self.key, self.name = project["key"], project["name"]
        self.dir = REPO_ROOT / project["dir"]

    def stage(self, session: Session, run_id: int) -> Staged:
        files = {alias: self.dir / name for alias, name in self.config["files"].items()}
        rows = {alias: read_table(path) for alias, path in files.items()}
        file_ids = {alias: add_source_file(session, run_id, path, len(rows[alias]))
                    for alias, path in files.items()}

        staged = Staged()
        tables = self.config.get("tables", {})
        unknown = set(tables) - set(CANONICAL)
        if unknown:
            raise ValueError(f"{self.key}: not canonical tables: {sorted(unknown)}")
        for table in CANONICAL:
            spec = tables.get(table)
            if spec is None:
                write_staging(session, table, [])
                continue
            extra = list(spec.get("extra", {}))
            write_staging(session, table, self.map_rows(spec, rows, file_ids[spec["from"]]),
                          columns=CANONICAL[table] + extra)
            staged.supplied.append(table)

        used = {path.name for path in files.values()}
        staged.unmapped_files = sorted(p.name for p in self.dir.iterdir()
                                       if p.is_file() and p.name not in used | IGNORED_FILES)
        return staged

    def map_rows(self, spec: dict, rows: dict[str, list[dict]], file_id: int) -> list[dict]:
        out = []
        for i, source in enumerate(rows[spec["from"]], start=1):
            if not matches(source, spec.get("where", {})):
                continue
            row = dict(source)  # source columns, plus "alias.Column" for each join
            if not self.join(row, spec.get("join", []), rows):
                continue
            mapped = {"source_file_id": file_id, "source_row": i}
            for column, source_column in {**spec.get("columns", {}),
                                          **spec.get("extra", {})}.items():
                mapped[column] = row.get(source_column, "")
            mapped |= spec.get("constants", {})
            for column, template in spec.get("templates", {}).items():
                mapped[column] = template.format_map(row)
            for column, mapping in spec.get("values", {}).items():
                mapped[column] = mapping.get(mapped[column], mapped[column])
            out.append(mapped)
        return out

    @staticmethod
    def join(row: dict, joins: list[dict], rows: dict[str, list[dict]]) -> bool:
        """Add each lookup's columns to row as "alias.Column". False: a required one missed."""
        for j in joins:
            found = [r for r in rows[j["file"]]
                     if r.get(j["key"]) == row.get(j["on"]) and matches(r, j.get("where", {}))]
            if len(found) > 1:
                raise ValueError(f"join {j['as']}: {row.get(j['on'])} matches {len(found)} rows; "
                                 "joins are many-to-one")
            if not found and j.get("required", True):
                return False
            for column, value in (found[0] if found else {}).items():
                row[f"{j['as']}.{column}"] = value
        return True
