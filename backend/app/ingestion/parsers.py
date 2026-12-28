import io

import chardet
import pandas as pd


class UnsupportedFileTypeError(Exception):
    pass


class FileParseError(Exception):
    pass


SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xls"}


def detect_encoding(raw_bytes: bytes) -> str:
    if not raw_bytes:
        return "utf-8"
    result = chardet.detect(raw_bytes)
    encoding = result.get("encoding") or "utf-8"
    # chardet sometimes returns low-confidence exotic encodings for small/ASCII
    # samples; fall back to utf-8 when confidence is too low to trust.
    if result.get("confidence", 0) < 0.5:
        encoding = "utf-8"
    return encoding


NOT_A_WORKBOOK = (
    "This file isn't an Excel workbook, even though its name ends in .xls or .xlsx. "
    "Files exported from websites are often a CSV or a web page with an Excel name: "
    "open it in Excel and save it as .xlsx or CSV, then upload that."
)


def _excel_error(exc: Exception) -> FileParseError:
    # pandas picks the reader from the file's content (.xlsx -> openpyxl, old .xls -> xlrd),
    # whatever the name says; when the content is neither it can't pick one.
    if "format cannot be determined" in str(exc):
        return FileParseError(NOT_A_WORKBOOK)
    return FileParseError(f"Could not read Excel file: {exc}")


def list_excel_sheets(raw_bytes: bytes) -> list[str]:
    try:
        workbook = pd.ExcelFile(io.BytesIO(raw_bytes))
    except Exception as exc:  # noqa: BLE001 - surfaced as a clear, typed error
        raise _excel_error(exc) from exc
    return workbook.sheet_names


def describe_excel_sheets(raw_bytes: bytes, preview_columns: int = 6) -> list[dict]:
    """Every sheet with its size and first column names, for choosing one to import."""
    try:
        frames = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=None)
    except Exception as exc:  # noqa: BLE001
        raise _excel_error(exc) from exc
    return [
        {
            "name": str(name),
            "rows": int(len(df)),
            "columns": int(df.shape[1]),
            "column_names": [str(c) for c in df.columns[:preview_columns]],
        }
        for name, df in frames.items()
    ]


def resolve_excel_sheet(raw_bytes: bytes, sheet_name: str | None) -> str:
    """The sheet to import: the one asked for (it must exist), else the first."""
    sheets = list_excel_sheets(raw_bytes)
    if not sheets:
        raise FileParseError("This workbook has no sheets")
    if sheet_name is None or sheet_name == "":
        return sheets[0]
    if sheet_name not in sheets:
        raise FileParseError(f"This workbook has no sheet called '{sheet_name}'. Its sheets: {', '.join(sheets)}")
    return sheet_name


def parse_csv(raw_bytes: bytes) -> pd.DataFrame:
    encoding = detect_encoding(raw_bytes)
    try:
        return pd.read_csv(io.BytesIO(raw_bytes), encoding=encoding)
    except Exception as exc:  # noqa: BLE001
        raise FileParseError(f"Could not parse CSV ({encoding}): {exc}") from exc


def parse_excel(raw_bytes: bytes, sheet_name: str | None = None) -> pd.DataFrame:
    try:
        sheet_name = resolve_excel_sheet(raw_bytes, sheet_name)
        return pd.read_excel(io.BytesIO(raw_bytes), sheet_name=sheet_name)
    except FileParseError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise FileParseError(f"Could not parse Excel sheet '{sheet_name}': {exc}") from exc


def parse_uploaded_file(filename: str, raw_bytes: bytes, sheet_name: str | None = None) -> pd.DataFrame:
    lower = filename.lower()
    if lower.endswith(".csv"):
        return parse_csv(raw_bytes)
    if lower.endswith(".xlsx") or lower.endswith(".xls"):
        return parse_excel(raw_bytes, sheet_name=sheet_name)
    raise UnsupportedFileTypeError(
        f"'{filename}' has an unsupported extension. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
    )
