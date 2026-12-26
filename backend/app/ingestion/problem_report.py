"""The import problems report: every row the upload flagged, as a CSV to open in a spreadsheet."""

import csv
import io
import math

import pandas as pd

# A cell starting with one of these is run as a formula by Excel and Sheets
# (CSV injection), so it gets a leading apostrophe and is shown as text.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _cell(value) -> object:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def problem_kind(message: str) -> str:
    if message.startswith("Duplicate of an earlier row"):
        return "duplicate"
    if message.startswith("Row is entirely empty"):
        return "empty"
    return "other"


def summarize_problems(report: list[dict] | None) -> dict[str, int]:
    counts = {"duplicate": 0, "empty": 0, "other": 0}
    for issue in report or []:
        counts[problem_kind(str(issue.get("message", "")))] += 1
    return counts


def build_problem_csv(report: list[dict] | None, df: pd.DataFrame | None) -> str:
    """One line per problem: its row in the original file (the header is row 1),
    the column if any, the problem, then that row's values when the data is available."""
    columns = [str(c) for c in df.columns] if df is not None else []
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Row in file", "Column", "Problem", *columns])
    for issue in report or []:
        index = issue.get("row_index", -1)
        row_in_file = index + 2 if isinstance(index, int) and index >= 0 else ""
        values = []
        if df is not None and row_in_file != "" and index in df.index:
            values = [_cell(v) for v in df.loc[index].tolist()]
        writer.writerow([row_in_file, _cell(issue.get("column") or ""), _cell(issue.get("message", "")), *values])
    return out.getvalue()
