"""A config-driven adapter for sources made of tables: CSV, xlsx and JSON files (W7-02, W7-03).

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
    explode    a column holding a list (JSON): one row per list item, with the item in that
               column and its position (from 1) in "<column>.n". A missing, null or empty list gives no rows
    distinct   one row per different combination of these columns, taken from the first row
               that has it. For things the source only implies, such as the tests behind a
               list of runs. Rows that share the key must map to the same values

Each staging row keeps the file and line of its `from` row, so source_row is that file's
row number (1 = first data row; in a sheet, the row under the header). Blank rows are skipped
without renumbering the rows after them. In a JSON file it is the object's place in the list;
with explode it counts list items through the whole file instead, because source_row must be
unique, so keep the object's own ID in extra. Canonical tables the config doesn't name are
created empty: the source doesn't supply them.

The config is checked when it is loaded, so a typo fails there rather than loading blanks.
"""

import json
import string
import tomllib
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from delivery_assurance.adapters.contract import (CANONICAL, Staged, add_source_file,
                                                  write_staging)
from delivery_assurance.staging import REPO_ROOT, read_csv

IGNORED_FILES = {"README.md"}  # notes for people, not data
BOOKKEEPING = {"source_file_id", "source_row"}
SPEC_KEYS = {"from", "where", "join", "columns", "constants", "templates", "values", "extra",
             "explode", "distinct"}
JOIN_KEYS = {"as", "file", "on", "key", "where", "required"}


def read_xlsx(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """The first sheet as text rows keyed by its header row. Empty cells become ''.

    A blank row inside the data is kept (as all '') so the rows below it keep their row
    numbers; map_rows skips it. Blank rows at the end are dropped. An empty sheet has none.
    """
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = [["" if v is None else str(v) for v in row]
                for row in wb.worksheets[0].iter_rows(values_only=True)]
    finally:
        wb.close()
    while rows and not any(rows[-1]):
        rows.pop()
    if not rows:
        return [], []
    header = rows[0]
    return header, [dict(zip(header, r)) for r in rows[1:]]


def read_json(path: Path) -> list[dict]:
    """A JSON list of flat objects, as text rows. A list of plain values stays a list (explode
    splits it; mapped as it is, it becomes "a; b"). Anything nested deeper is refused, because
    turning it into text would hide its structure."""
    def as_text(v) -> str:
        if isinstance(v, (dict, list)):
            raise ValueError(f"{path.name}: nested values are not supported: {v!r}")
        return "" if v is None else v if isinstance(v, str) else json.dumps(v)

    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(o, dict) for o in data):
        raise ValueError(f"{path.name}: expected a JSON list of objects")
    return [{k: [as_text(i) for i in v] if isinstance(v, list) else as_text(v)
             for k, v in o.items()} for o in data]


def explode(rows: list[dict], column: str) -> list[dict]:
    """One row per item of the list in `column`, numbered from 1 in "<column>.n". A missing,
    null or empty list gives no rows."""
    out = []
    for row in rows:
        items = row.get(column) or []   # read_json gives "" for null
        if not isinstance(items, list):
            raise ValueError(f"explode: {column} is not a list: {items!r}")
        out += [{**row, column: item, f"{column}.n": str(n)} for n, item in enumerate(items, 1)]
    return out


def needed(row: dict, column: str, setting: str) -> str:
    """A column that a row's identity is built from: a blank would hide a typo or sparse JSON."""
    if column not in row:
        raise ValueError(f"{setting}: the source row has no column {column!r}")
    return row[column]


class KeyFormatter(string.Formatter):
    """str.format with each field name taken whole as a key, so "{scope.Release}" reads the
    joined column "scope.Release" instead of an attribute of row["scope"]."""

    def get_field(self, field_name, args, kwargs):
        return needed(kwargs, field_name, "templates"), field_name


FORMATTER = KeyFormatter()


def read_table(path: Path) -> list[dict]:
    if path.suffix == ".csv":
        return read_csv(path)[1]
    if path.suffix == ".xlsx":
        return read_xlsx(path)[1]
    if path.suffix == ".json":
        return read_json(path)
    raise ValueError(f"{path.name}: the tabular adapter reads .csv, .xlsx and .json only")


def matches(row: dict[str, str], where: dict[str, str]) -> bool:
    return all(row.get(column) == value for column, value in where.items())


class TabularAdapter:
    kind = "tabular"

    def __init__(self, config_path: Path):
        self.config_path = config_path
        self.config = tomllib.loads(config_path.read_text(encoding="utf-8"))
        project = self.config["project"]
        self.key, self.name = project["key"], project["name"]
        self.dir = REPO_ROOT / project["dir"]
        self.validate()

    def validate(self) -> None:
        """Refuse config typos: unknown tables, files or target columns, and extra columns
        that would shadow a canonical or bookkeeping one."""
        files = set(self.config["files"])
        for table, spec in self.config.get("tables", {}).items():
            if table not in CANONICAL:
                raise ValueError(f"{self.key}: not a canonical table: {table}")
            where = f"{self.key} tables.{table}"
            unknown = set(spec) - SPEC_KEYS
            if unknown:
                raise ValueError(f"{where}: unknown settings: {sorted(unknown)}")
            canonical, extra = set(CANONICAL[table]), set(spec.get("extra", {}))
            if spec.get("from") not in files:
                raise ValueError(f"{where}: from = {spec.get('from')!r} is not in [files]")
            distinct = spec.get("distinct", ["-"])
            if not (isinstance(distinct, list) and distinct
                    and all(isinstance(c, str) and c for c in distinct)):
                raise ValueError(f"{where}: distinct must be a list of column names")
            if not (isinstance(spec.get("explode", "-"), str) and spec.get("explode", "-")):
                raise ValueError(f"{where}: explode must be one column name")
            for j in spec.get("join", []):
                unknown, missing = set(j) - JOIN_KEYS, {"as", "file", "on", "key"} - set(j)
                if unknown or missing:
                    raise ValueError(f"{where}: join {j.get('as')}: unknown settings "
                                     f"{sorted(unknown)}, missing settings {sorted(missing)}")
                if not isinstance(j.get("required", True), bool):
                    raise ValueError(f"{where}: join {j['as']}: required must be true or false")
                if j.get("file") not in files:
                    raise ValueError(f"{where}: join {j.get('as')} file is not in [files]")
            clash = extra & (canonical | BOOKKEEPING)
            if clash:
                raise ValueError(f"{where}: extra columns {sorted(clash)} are canonical or "
                                 "bookkeeping names")
            for part in ("columns", "constants", "templates"):
                unknown = set(spec.get(part, {})) - canonical
                if unknown:
                    raise ValueError(f"{where}.{part}: not canonical columns: {sorted(unknown)}")
            unknown = set(spec.get("values", {})) - canonical - extra
            if unknown:
                raise ValueError(f"{where}.values: not target columns: {sorted(unknown)}")

    def stage(self, session: Session, run_id: int) -> Staged:
        files = {alias: self.dir / name for alias, name in self.config["files"].items()}
        rows = {alias: read_table(path) for alias, path in files.items()}
        file_ids = {alias: add_source_file(session, run_id, path,
                                           sum(1 for r in rows[alias] if any(r.values())))
                    for alias, path in files.items()}

        staged = Staged()
        tables = self.config.get("tables", {})
        for table in CANONICAL:
            spec = tables.get(table)
            if spec is None:
                write_staging(session, table, [])
                continue
            extra = list(spec.get("extra", {}))
            try:
                mapped = self.map_rows(spec, rows, file_ids[spec["from"]])
            except ValueError as e:
                raise ValueError(f"{self.key} tables.{table}: {e}") from e
            write_staging(session, table, mapped,
                          columns=CANONICAL[table] + extra)
            staged.supplied.append(table)

        staged.unmapped_files = self.unmapped_files()
        return staged

    def unmapped_files(self) -> list[str]:
        """Files in the source folder that the config reads nothing from."""
        used = set(self.config["files"].values())
        return sorted(p.name for p in self.dir.iterdir()
                      if p.is_file() and p.name not in used | IGNORED_FILES)

    def map_rows(self, spec: dict, rows: dict[str, list[dict]], file_id: int) -> list[dict]:
        out = []
        sources = rows[spec["from"]]
        if "explode" in spec:
            sources = explode(sources, spec["explode"])
        first: dict[tuple, dict] = {}   # distinct key -> the row that was kept for it
        for i, source in enumerate(sources, start=1):
            if not any(source.values()) or not matches(source, spec.get("where", {})):
                continue
            row = dict(source)  # source columns, plus "alias.Column" for each join
            if not self.join(row, spec.get("join", []), rows):
                continue
            mapped = {"source_file_id": file_id, "source_row": i}
            for column, source_column in {**spec.get("columns", {}),
                                          **spec.get("extra", {})}.items():
                value = row.get(source_column, "")
                mapped[column] = "; ".join(value) if isinstance(value, list) else value
            mapped |= spec.get("constants", {})
            for column, template in spec.get("templates", {}).items():
                mapped[column] = FORMATTER.vformat(template, (), row)
            for column, mapping in spec.get("values", {}).items():
                mapped[column] = mapping.get(mapped[column], mapped[column])
            if "distinct" in spec:
                key = tuple(needed(row, c, "distinct") for c in spec["distinct"])
                kept = first.setdefault(key, mapped)
                if kept is not mapped:
                    if {**kept, "source_row": i} != mapped:
                        raise ValueError(f"distinct {key}: rows {kept['source_row']} and {i} "
                                         "map to different values")
                    continue
            out.append(mapped)
        return out

    @staticmethod
    def join(row: dict, joins: list[dict], rows: dict[str, list[dict]]) -> bool:
        """Add each lookup's columns to row as "alias.Column". False: a required one missed."""
        for j in joins:
            value = row.get(j["on"])
            # A blank key matches nothing, as in SQL: it would otherwise match blank keys.
            found = [] if not value else [
                r for r in rows[j["file"]]
                if r.get(j["key"]) == value and matches(r, j.get("where", {}))]
            if len(found) > 1:
                raise ValueError(f"join {j['as']}: {row.get(j['on'])} matches {len(found)} rows; "
                                 "joins are many-to-one")
            if not found and j.get("required", True):
                return False
            for column, value in (found[0] if found else {}).items():
                row[f"{j['as']}.{column}"] = value
        return True
