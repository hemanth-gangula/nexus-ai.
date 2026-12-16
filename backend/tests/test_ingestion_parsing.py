import io

import pandas as pd
import pytest

from app.ingestion.parsers import (
    FileParseError,
    UnsupportedFileTypeError,
    detect_encoding,
    parse_csv,
    parse_uploaded_file,
)
from app.ingestion.schema_inference import infer_schema
from app.ingestion.validation import validate_dataframe


def _csv_bytes(text: str) -> bytes:
    return text.encode("utf-8")


def test_parse_csv_reads_real_rows():
    df = parse_csv(_csv_bytes("region,revenue\nEast,100\nWest,200\n"))
    assert list(df.columns) == ["region", "revenue"]
    assert len(df) == 2
    assert df.iloc[0]["revenue"] == 100


def test_parse_csv_raises_typed_error_on_empty_file():
    with pytest.raises(FileParseError):
        parse_csv(b"")


def test_parse_uploaded_file_rejects_unsupported_extension():
    with pytest.raises(UnsupportedFileTypeError):
        parse_uploaded_file("data.txt", b"hello")


def test_detect_encoding_falls_back_to_utf8_for_empty_input():
    assert detect_encoding(b"") == "utf-8"


def test_infer_schema_distinguishes_types():
    df = pd.DataFrame(
        {
            "id": [1, 2, 3],
            "revenue": [100.5, 200.25, 300.0],
            "region": ["East", "West", "East"],
            "signed_up": ["2024-01-01", "2024-02-15", "2024-03-20"],
            "active": [True, False, True],
        }
    )
    schema = infer_schema(df)
    by_name = {c["name"]: c for c in schema}
    assert by_name["id"]["inferred_type"] == "integer"
    assert by_name["revenue"]["inferred_type"] == "float"
    assert by_name["region"]["inferred_type"] == "string"
    assert by_name["signed_up"]["inferred_type"] == "datetime"
    assert by_name["active"]["inferred_type"] == "boolean"
    assert by_name["region"]["unique_count"] == 2


def test_validate_dataframe_flags_duplicates_and_empty_rows_without_dropping_anything():
    df = pd.DataFrame(
        {
            "a": [1, 1, None, 2],
            "b": [2, 2, None, 3],
        }
    )
    result = validate_dataframe(df)
    assert result.total_rows == 4
    assert result.duplicate_row_count == 1  # row 1 duplicates row 0
    assert result.valid_rows == 2  # rows 0 and 3 are neither duplicate nor empty
    assert result.status == "partial"
    messages = [issue.message for issue in result.issues]
    assert any("Duplicate" in m for m in messages)
    assert any("empty" in m for m in messages)


def test_validate_dataframe_reports_success_when_clean():
    df = pd.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]})
    result = validate_dataframe(df)
    assert result.status == "success"
    assert result.error_count == 0
    assert result.valid_rows == 3
