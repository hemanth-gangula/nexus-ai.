import threading

import duckdb
import pandas as pd

from app.ai.sql_validator import ValidatedQuery

DEFAULT_TIMEOUT_SECONDS = 10


class QueryTimeoutError(Exception):
    pass


class QueryExecutionError(Exception):
    pass


def execute_validated_query(
    df: pd.DataFrame, validated: ValidatedQuery, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
) -> dict:
    """Executes already-validated, read-only SQL against ONLY this one
    dataset's in-memory dataframe via DuckDB - never against the real
    application database, so there is no cross-tenant or cross-table data
    exposure possible even if validation somehow missed something. A
    thread-based timeout guards against pathological queries (e.g. a huge
    CROSS JOIN) hanging the request indefinitely."""
    connection = duckdb.connect(":memory:")
    connection.register("dataset", df)

    result_holder: dict = {}
    error_holder: dict = {}

    def _run():
        try:
            relation = connection.sql(validated.sql)
            result_holder["columns"] = [desc[0] for desc in relation.description]
            result_holder["rows"] = relation.fetchall()
        except Exception as exc:  # noqa: BLE001 - surfaced as a typed error below
            error_holder["error"] = exc

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    thread.join(timeout=timeout_seconds)

    if thread.is_alive():
        connection.interrupt()
        thread.join(timeout=2)
        connection.close()
        raise QueryTimeoutError(f"Query exceeded the {timeout_seconds}s execution limit and was cancelled")

    connection.close()

    if "error" in error_holder:
        raise QueryExecutionError(str(error_holder["error"]))

    columns = result_holder.get("columns", [])
    rows = result_holder.get("rows", [])
    return {
        "columns": columns,
        "rows": [dict(zip(columns, row)) for row in rows],
        "row_count": len(rows),
    }
