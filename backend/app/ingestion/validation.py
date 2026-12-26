from dataclasses import dataclass, field

import pandas as pd


@dataclass
class ValidationIssue:
    row_index: int
    column: str | None
    message: str


@dataclass
class ValidationResult:
    total_rows: int
    valid_rows: int
    duplicate_row_count: int
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return len(self.issues)

    @property
    def status(self) -> str:
        if self.total_rows == 0:
            return "failed"
        if self.error_count == 0:
            return "success"
        if self.valid_rows == 0:
            return "failed"
        return "partial"

    def to_report(self) -> list[dict]:
        return [
            {"row_index": issue.row_index, "column": issue.column, "message": issue.message}
            for issue in self.issues
        ]


def flagged_row_mask(df: pd.DataFrame) -> pd.Series:
    """Rows the upload flags and doesn't import: exact repeats of an earlier row, and entirely empty rows."""
    return df.duplicated(keep="first") | df.isna().all(axis=1)


def imported_rows(df: pd.DataFrame) -> pd.DataFrame:
    """The rows a dataset is made of: the file minus its flagged rows (which
    the import problems report lists). This is what `valid_rows` counts."""
    return df[~flagged_row_mask(df)].reset_index(drop=True)


def validate_dataframe(df: pd.DataFrame) -> ValidationResult:
    """Every row is accounted for: counted as valid, flagged with a specific
    issue, or counted among duplicates - never silently dropped."""
    total_rows = len(df)
    issues: list[ValidationIssue] = []

    if df.columns.duplicated().any():
        dup_cols = df.columns[df.columns.duplicated()].tolist()
        issues.append(ValidationIssue(row_index=-1, column=None, message=f"Duplicate column names: {dup_cols}"))

    duplicate_mask = df.duplicated(keep="first")
    duplicate_row_count = int(duplicate_mask.sum())
    for idx in df.index[duplicate_mask]:
        issues.append(
            ValidationIssue(row_index=int(idx), column=None, message="Duplicate of an earlier row")
        )

    fully_empty_mask = df.isna().all(axis=1)
    for idx in df.index[fully_empty_mask & ~duplicate_mask]:
        issues.append(ValidationIssue(row_index=int(idx), column=None, message="Row is entirely empty"))

    flagged_rows = set(df.index[duplicate_mask]) | set(df.index[fully_empty_mask])
    valid_rows = total_rows - len(flagged_rows)

    return ValidationResult(
        total_rows=total_rows,
        valid_rows=valid_rows,
        duplicate_row_count=duplicate_row_count,
        issues=issues,
    )
