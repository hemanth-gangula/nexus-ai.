import pandas as pd

from app.ai.groq_client import ChatClient
from app.ai.prompts import build_explanation_system_prompt, build_explanation_user_prompt, build_sql_system_prompt
from app.ai.query_engine import QueryExecutionError, QueryTimeoutError, execute_validated_query
from app.ai.sql_validator import UnsafeSQLError, validate_select_only_sql
from app.observability.tracing import llm_purpose


class AiService:
    """Orchestrates NL -> SQL -> validate -> execute -> explain. Takes the
    chat client as a constructor argument (dependency injection) rather
    than reaching for a global - this is what makes every branch here
    testable with a fake client, with no real API key or network call."""

    def __init__(self, client: ChatClient | None):
        self.client = client

    def ask(self, df: pd.DataFrame, columns: list[dict], question: str) -> dict:
        if self.client is None:
            return {
                "blocked": True,
                "blocked_reason": "groq_not_configured",
                "question": question,
                "generated_sql": None,
                "validated_sql": None,
                "columns": None,
                "rows": None,
                "row_count": None,
                "explanation": None,
            }

        system_prompt = build_sql_system_prompt(columns)
        with llm_purpose("nl_sql.generate_sql"):
            raw_sql = self.client.complete(system_prompt, question).strip()
        # Models sometimes wrap SQL in markdown fences despite instructions
        # not to - strip them defensively before validation, never before.
        if raw_sql.startswith("```"):
            raw_sql = raw_sql.strip("`")
            if raw_sql.lower().startswith("sql"):
                raw_sql = raw_sql[3:].strip()

        allowed_columns = [c["name"] for c in columns]
        try:
            validated = validate_select_only_sql(raw_sql, allowed_columns=allowed_columns)
        except UnsafeSQLError as exc:
            return {
                "blocked": False,
                "blocked_reason": None,
                "question": question,
                "generated_sql": raw_sql,
                "validated_sql": None,
                "sql_rejected": True,
                "rejection_reason": str(exc),
                "columns": None,
                "rows": None,
                "row_count": None,
                "explanation": None,
            }

        try:
            execution = execute_validated_query(df, validated)
        except (QueryExecutionError, QueryTimeoutError) as exc:
            return {
                "blocked": False,
                "blocked_reason": None,
                "question": question,
                "generated_sql": raw_sql,
                "validated_sql": validated.sql,
                "sql_rejected": False,
                "execution_failed": True,
                "execution_error": str(exc),
                "columns": None,
                "rows": None,
                "row_count": None,
                "explanation": None,
            }

        explanation_prompt = build_explanation_user_prompt(
            question, validated.sql, execution["columns"], execution["rows"]
        )
        with llm_purpose("nl_sql.explain"):
            explanation = self.client.complete(build_explanation_system_prompt(), explanation_prompt).strip()

        return {
            "blocked": False,
            "blocked_reason": None,
            "question": question,
            "generated_sql": raw_sql,
            "validated_sql": validated.sql,
            "sql_rejected": False,
            "execution_failed": False,
            "columns": execution["columns"],
            "rows": execution["rows"],
            "row_count": execution["row_count"],
            "explanation": explanation,
        }
