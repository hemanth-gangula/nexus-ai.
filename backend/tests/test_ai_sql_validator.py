import pytest

from app.ai.sql_validator import UnsafeSQLError, validate_select_only_sql


def test_accepts_a_simple_select():
    result = validate_select_only_sql("SELECT region, revenue FROM dataset")
    assert "SELECT" in result.sql.upper()
    assert "LIMIT" in result.sql.upper()


def test_injects_default_limit_when_missing():
    result = validate_select_only_sql("SELECT * FROM dataset")
    assert result.row_limit == 500
    assert "LIMIT 500" in result.sql.upper()


def test_caps_an_excessive_explicit_limit():
    result = validate_select_only_sql("SELECT * FROM dataset LIMIT 999999")
    assert result.row_limit == 5000


def test_honors_a_reasonable_explicit_limit():
    result = validate_select_only_sql("SELECT * FROM dataset LIMIT 10")
    assert result.row_limit == 10


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DELETE FROM dataset",
        "DROP TABLE dataset",
        "UPDATE dataset SET revenue = 0",
        "INSERT INTO dataset VALUES (1, 2)",
        "ALTER TABLE dataset ADD COLUMN hacked INT",
        "ATTACH 'evil.db' AS evil",
        "SELECT * FROM dataset; DROP TABLE dataset;",
        "PRAGMA table_info(dataset)",
        "COPY dataset TO '/etc/passwd'",
    ],
)
def test_rejects_mutations_and_dangerous_statements(malicious_sql):
    with pytest.raises(UnsafeSQLError):
        validate_select_only_sql(malicious_sql)


def test_rejects_queries_against_other_tables():
    with pytest.raises(UnsafeSQLError):
        validate_select_only_sql("SELECT * FROM users")


def test_rejects_queries_against_other_tables_via_join():
    with pytest.raises(UnsafeSQLError):
        validate_select_only_sql("SELECT * FROM dataset JOIN organizations ON dataset.id = organizations.id")


def test_allows_ctes_that_only_reference_the_allowed_table():
    sql = "WITH recent AS (SELECT * FROM dataset) SELECT * FROM recent"
    result = validate_select_only_sql(sql)
    assert result is not None


def test_rejects_column_not_in_allowlist():
    with pytest.raises(UnsafeSQLError):
        validate_select_only_sql("SELECT ssn FROM dataset", allowed_columns=["region", "revenue"])


def test_accepts_column_in_allowlist():
    result = validate_select_only_sql("SELECT region, revenue FROM dataset", allowed_columns=["region", "revenue"])
    assert result is not None


def test_rejects_empty_query():
    with pytest.raises(UnsafeSQLError):
        validate_select_only_sql("   ")


def test_rejects_unparseable_sql():
    with pytest.raises(UnsafeSQLError):
        validate_select_only_sql("SELEKT * FORM dataset WAT")


def test_accepts_order_by_a_projection_alias():
    # Real query shape Groq produced live (2026-12-21), previously rejected
    # because the alias was checked against the dataset's column allowlist.
    result = validate_select_only_sql(
        "SELECT region, SUM(revenue) AS total_revenue FROM dataset GROUP BY region ORDER BY total_revenue DESC",
        allowed_columns=["region", "revenue"],
    )
    assert "total_revenue" in result.sql


def test_accepts_alias_defined_in_a_cte_and_referenced_outside_it():
    validate_select_only_sql(
        "WITH t AS (SELECT region, SUM(revenue) AS tot FROM dataset GROUP BY region) SELECT region, tot FROM t",
        allowed_columns=["region", "revenue"],
    )


def test_alias_support_does_not_let_unknown_source_columns_through():
    with pytest.raises(UnsafeSQLError):
        validate_select_only_sql(
            "SELECT region, SUM(salary) AS total FROM dataset GROUP BY region ORDER BY total",
            allowed_columns=["region", "revenue"],
        )
