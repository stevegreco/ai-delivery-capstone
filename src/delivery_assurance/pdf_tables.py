"""W4-01: read a ruled PDF table into rows, repairing text that overflows its cell.

Why not just crop each cell? Some cells in the corpus hold text wider than the
cell. The PDF still draws it, spilling into the next column, so cropping by
cell borders cuts words in half and mixes two cells' letters together:

    naive crop:  'P0 requirement has no active tes' | 'tCoverage gap must be reviewed'
    repaired:    'P0 requirement has no active test' | 'Coverage gap must be reviewed'

The repair uses drawing order instead of geometry. The generator draws one
cell's text, then the next, so a "run" of characters belongs to the cell where
the run STARTS. A new run starts when the next character:
    - jumps back to the left, or down a line (the next cell or a wrapped line)
    - leaves a gap wider than a space
    - lands exactly where a column's text begins (its left border + padding)
      AND is not glued to the previous letter. This catches an overflow that
      runs straight into the next cell's text ("testCoverage": 't' ends at
      165.87, 'C' starts at the column's 167.24). Letters inside one word
      touch exactly (x0 == previous x1), so a word that merely crosses that
      x (DOC-07 "field": 'e' at 171.21 vs 170.84) is not split.
"""

from dataclasses import dataclass

JUMP_BACK = 0.5     # points: any move left of the previous character's end
GAP = 4.0           # points: wider than a space at the table's 7.4pt font
SAME_LINE = 2.0     # points of vertical drift still counted as the same line
AT_TEXT_START = 0.05  # points: column text starts are exact positions
GLUED = 0.01        # points: letters in one word touch exactly


@dataclass
class TableRead:
    header: list[str]
    rows: list[list[str]]
    repaired_cells: list[tuple[int, int]]  # (row, col) where the naive crop was wrong
    bbox: tuple[float, float, float, float]


def column_starts(table) -> list[float]:
    return [cell[0] for cell in table.rows[0].cells]


def text_starts(page, table, starts: list[float]) -> list[float]:
    """Where text begins in each column (border + padding), measured on the header row."""
    top, bottom = table.rows[0].bbox[1], table.rows[0].bbox[3]
    header_chars = [c for c in page.chars if top <= c["top"] and c["bottom"] <= bottom]
    edges = starts[1:] + [table.bbox[2]]
    return [min(c["x0"] for c in header_chars if lo <= c["x0"] < hi)
            for lo, hi in zip(starts, edges)]


def split_runs(chars: list[dict], text_start_xs: list[float]) -> list[list[dict]]:
    runs: list[list[dict]] = []
    prev = None
    for c in chars:  # page.chars is in drawing order
        starts_new = (
            prev is None
            or c["x0"] < prev["x1"] - JUMP_BACK
            or c["x0"] - prev["x1"] > GAP
            or abs(c["top"] - prev["top"]) > SAME_LINE
            or (any(abs(c["x0"] - x) < AT_TEXT_START for x in text_start_xs)
                and c["x0"] - prev["x1"] > GLUED)
        )
        if starts_new:
            runs.append([c])
        else:
            runs[-1].append(c)
        prev = c
    return runs


def read_row(page, row, starts: list[float], text_start_xs: list[float]) -> list[str]:
    top, bottom = row.bbox[1], row.bbox[3]
    chars = [c for c in page.chars if top - 1 <= c["top"] and c["bottom"] <= bottom + 1]
    cells = [""] * len(starts)
    for run in split_runs(chars, text_start_xs):
        col = max(i for i, x in enumerate(starts) if run[0]["x0"] >= x - 1)
        text = "".join(ch["text"] for ch in run).strip()
        cells[col] = f"{cells[col]} {text}".strip()
    return cells


def read_table(page, table) -> TableRead:
    starts = column_starts(table)
    text_start_xs = text_starts(page, table, starts)
    rows = [read_row(page, row, starts, text_start_xs) for row in table.rows]
    naive = table.extract()
    repaired = [(r, c) for r, row in enumerate(rows) for c, cell in enumerate(row)
                if (naive[r][c] or "").replace("\n", " ").strip() != cell]
    return TableRead(header=rows[0], rows=rows[1:], repaired_cells=repaired,
                     bbox=tuple(round(v, 1) for v in table.bbox))
