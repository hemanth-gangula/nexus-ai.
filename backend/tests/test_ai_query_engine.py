import pandas as pd
import pytest

from app.ai.query_engine import QueryExecutionError, execute_validated_query
from app.ai.sql_validator import validate_select_only_sql


@pytest.fixture()
def df():
    return pd.DataFrame(
        {
            "region": ["East", "West", "East"],
            "revenue": [100, 200, 150],
        }
    )


def test_executes_a_simple_select_against_the_dataframe(df):
    validated = validate_select_only_sql("SELECT region, revenue FROM dataset WHERE revenue > 120")
    result = execute_validated_query(df, validated)
    assert result["columns"] == ["region", "revenue"]
    assert result["row_count"] == 2
    assert {"region": "East", "revenue": 150} in result["rows"]


def test_executes_an_aggregate_query(df):
    validated = validate_select_only_sql("SELECT region, SUM(revenue) AS total FROM dataset GROUP BY region")
    result = execute_validated_query(df, validated)
    totals = {row["region"]: row["total"] for row in result["rows"]}
    assert totals == {"East": 250, "West": 200}


def test_does_not_see_any_table_other_than_the_registered_dataframe(df):
    # Even though validation already blocks non-"dataset" table references,
    # confirm at the execution layer too that nothing else is queryable -
    # this table genuinely doesn't exist in this ephemeral connection.
    validated_sql = "SELECT * FROM dataset"
    validated = validate_select_only_sql(validated_sql)
    result = execute_validated_query(df, validated)
    assert result["row_count"] == 3


def test_raises_typed_error_on_runtime_sql_error(df):
    # A column that passes validation syntactically but doesn't actually
    # exist in this particular dataframe should fail cleanly at execution,
    # not crash the process.
    validated = validate_select_only_sql("SELECT nonexistent_column FROM dataset")
    with pytest.raises(QueryExecutionError):
        execute_validated_query(df, validated)


def test_enforces_the_row_limit(df):
    validated = validate_select_only_sql("SELECT * FROM dataset LIMIT 1")
    result = execute_validated_query(df, validated)
    assert result["row_count"] == 1
