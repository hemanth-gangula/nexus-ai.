"""Validates LLM-generated SQL before it is ever executed. This is the
single most security-critical piece of Module 6 - per spec: read-only by
default, reject all mutation statements, enforce table/column allowlists,
apply limits, and never execute arbitrary model-generated code. We never
`exec()` anything; the validated SQL text is only ever handed to DuckDB's
SQL engine (app/ai/query_engine.py), which itself only ever sees one
already-authorized dataset's in-memory dataframe - never raw application
tables or other tenants' data."""

import sqlglot
from sqlglot import exp

ALLOWED_TABLE_NAME = "dataset"
DEFAULT_ROW_LIMIT = 500
MAX_ROW_LIMIT = 5000

# Anything that isn't a plain read (SELECT/WITH+SELECT) is rejected outright.
_FORBIDDEN_EXPRESSION_TYPES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.TruncateTable,
    exp.Attach,
    exp.Command,  # catches PRAGMA, COPY, EXPORT, and other engine commands
    exp.Merge,
    exp.Grant,
)


class UnsafeSQLError(Exception):
    pass


class ValidatedQuery:
    def __init__(self, sql: str, row_limit: int):
        self.sql = sql
        self.row_limit = row_limit


def validate_select_only_sql(raw_sql: str, allowed_columns: list[str] | None = None) -> ValidatedQuery:
    raw_sql = raw_sql.strip().rstrip(";")
    if not raw_sql:
        raise UnsafeSQLError("Empty query")

    # Reject multiple statements outright - a single semicolon-separated
    # batch is exactly the kind of thing that hides a mutation after a
    # harmless-looking SELECT.
    try:
        statements = sqlglot.parse(raw_sql, read="duckdb")
    except sqlglot.errors.ParseError as exc:
        raise UnsafeSQLError(f"Could not parse SQL: {exc}") from exc

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        raise UnsafeSQLError(f"Expected exactly one statement, got {len(statements)}")

    tree = statements[0]

    if not isinstance(tree, (exp.Select, exp.Union)):
        raise UnsafeSQLError(
            f"Only SELECT (or WITH ... SELECT) statements are permitted, got {type(tree).__name__}"
        )

    for forbidden_type in _FORBIDDEN_EXPRESSION_TYPES:
        if list(tree.find_all(forbidden_type)):
            raise UnsafeSQLError(f"Disallowed SQL construct: {forbidden_type.__name__}")

    # Table allowlist: every table reference in the query (including CTEs
    # and subqueries) must resolve to the one view we exposed, or be a CTE
    # name defined within the query itself.
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        table_name = table.name.lower()
        if table_name in cte_names:
            continue
        if table_name != ALLOWED_TABLE_NAME:
            raise UnsafeSQLError(
                f"Query references table '{table_name}', but only '{ALLOWED_TABLE_NAME}' is permitted"
            )

    if allowed_columns is not None:
        allowed_lower = {c.lower() for c in allowed_columns}
        # Names the query itself defines are legitimate references too:
        # projection aliases (`SUM(revenue) AS total_revenue ... ORDER BY
        # total_revenue`) and derived-table column lists (`AS t(a, b)`).
        # This never widens access: DuckDB only ever sees the one dataset
        # view, so an alias can only name something computed from it.
        # (Found live: Groq routinely writes ORDER BY <alias>, which was
        # being rejected as an unknown column.)
        defined_names = {a.alias.lower() for a in tree.find_all(exp.Alias) if a.alias}
        for table_alias in tree.find_all(exp.TableAlias):
            defined_names.update(c.name.lower() for c in table_alias.columns)
        allowed_lower |= defined_names
        for column in tree.find_all(exp.Column):
            col_name = column.name.lower()
            if col_name and col_name != "*" and col_name not in allowed_lower:
                raise UnsafeSQLError(f"Column '{col_name}' is not in the dataset's schema")

    # Enforce a row cap. If the model already included a LIMIT, honor it
    # but never let it exceed MAX_ROW_LIMIT; otherwise inject the default.
    existing_limit = tree.args.get("limit")
    if existing_limit is not None:
        try:
            limit_value = int(existing_limit.expression.this)
        except (AttributeError, ValueError):
            limit_value = DEFAULT_ROW_LIMIT
        row_limit = min(limit_value, MAX_ROW_LIMIT)
        tree.set("limit", exp.Limit(this=None, expression=exp.Literal.number(row_limit)))
    else:
        row_limit = DEFAULT_ROW_LIMIT
        tree = tree.limit(row_limit)

    return ValidatedQuery(sql=tree.sql(dialect="duckdb"), row_limit=row_limit)
