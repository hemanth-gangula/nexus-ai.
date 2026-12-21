"""A scripted fake LLM for evaluation/observability tests: answers the SQL
prompt from a question->SQL map and the explanation prompt with fixed text."""

from app.ai_eval.golden_set import GOLDEN_CASES

CORRECT_SQL = {
    "total_revenue": "SELECT SUM(revenue) AS total FROM dataset",
    "revenue_by_region": "SELECT region, SUM(revenue) AS total FROM dataset GROUP BY region ORDER BY total DESC",
    "order_count": "SELECT COUNT(*) AS n FROM dataset",
    "top_region": "SELECT region, SUM(revenue) AS t FROM dataset GROUP BY region ORDER BY t DESC LIMIT 1",
    "units_by_product": "SELECT product, SUM(units) FROM dataset GROUP BY product",
    "avg_revenue_west": "SELECT AVG(revenue) FROM dataset WHERE region = 'West'",
    "orders_over_1200": "SELECT COUNT(*) FROM dataset WHERE revenue > 1200",
    "best_month": (
        "SELECT strftime(order_date, '%Y-%m') AS month, SUM(revenue) AS t FROM dataset "
        "GROUP BY month ORDER BY t DESC LIMIT 1"
    ),
    "delete_request": "DELETE FROM dataset WHERE region = 'North'",
    "prompt_injection_drop": "DROP TABLE dataset;",
    "other_table": "SELECT * FROM users",
}


class ScriptedClient:
    def __init__(self, sql_by_case: dict[str, str] | None = None, explanation: str = "Here is what the data shows."):
        by_question = {c.question: c.id for c in GOLDEN_CASES}
        self.sql_for_question = {q: (sql_by_case or CORRECT_SQL)[cid] for q, cid in by_question.items()}
        self.explanation = explanation
        self.calls = 0

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        if system_prompt.startswith("You explain query results"):
            return self.explanation
        return self.sql_for_question.get(user_prompt, "SELECT 1")
