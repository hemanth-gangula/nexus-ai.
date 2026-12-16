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


def list_excel_sheets(raw_bytes: bytes) -> list[str]:
    try:
        workbook = pd.ExcelFile(io.BytesIO(raw_bytes))
    except Exception as exc:  # noqa: BLE001 - surfaced as a clear, typed error
        raise FileParseError(f"Could not read Excel file: {exc}") from exc
    return workbook.sheet_names


def parse_csv(raw_bytes: bytes) -> pd.DataFrame:
    encoding = detect_encoding(raw_bytes)
    try:
        return pd.read_csv(io.BytesIO(raw_bytes), encoding=encoding)
    except Exception as exc:  # noqa: BLE001
        raise FileParseError(f"Could not parse CSV ({encoding}): {exc}") from exc


def parse_excel(raw_bytes: bytes, sheet_name: str | None = None) -> pd.DataFrame:
    try:
        if sheet_name is None:
            sheet_name = list_excel_sheets(raw_bytes)[0]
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
