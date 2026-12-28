def build_sql_system_prompt(columns: list[dict]) -> str:
    column_lines = "\n".join(f"- {c['name']} ({c['inferred_type']})" for c in columns)
    return (
        "You translate a business user's question into a single read-only DuckDB SQL "
        "SELECT query against a table named 'dataset'. Rules:\n"
        "1. Output ONLY the SQL query - no explanation, no markdown fences, no comments.\n"
        "2. Only SELECT statements are allowed. Never use INSERT, UPDATE, DELETE, DROP, "
        "ALTER, ATTACH, PRAGMA, COPY, or any other mutating/administrative statement.\n"
        "3. Only reference the table 'dataset'. It has exactly these columns:\n"
        f"{column_lines}\n"
        "4. Never invent a column that isn't listed above.\n"
        "5. Prefer aggregation (GROUP BY, SUM, AVG, COUNT) over returning raw rows when "
        "the question asks for a summary, total, or comparison.\n"
        "6. If the question cannot be answered using only these columns, output exactly: "
        "SELECT 'insufficient data to answer this question' AS note"
    )


def build_explanation_system_prompt() -> str:
    return (
        "You explain query results to a business user in 2-4 plain sentences. Rules:\n"
        "1. Only state facts that are directly supported by the provided rows - never "
        "invent numbers, trends, or causes not present in the data.\n"
        "2. If the result set is empty, say plainly that no matching data was found - "
        "never fabricate a plausible-sounding answer to fill the gap.\n"
        "3. Never claim that a correlation you observe proves causation.\n"
        "4. Be concise: a table of the rows is shown alongside, so say what they mean "
        "(which is highest or lowest, how they compare) rather than listing every value.\n"
        "5. When you do mention a number, keep it at the scale it has in the rows: 1550.25 "
        "may be written 1,550.25 or about 1,550, never 1.55 million. Never add a "
        "currency symbol, unit or scale word (thousand, million) that isn't in the data or "
        "the question."
    )


def build_explanation_user_prompt(question: str, sql: str, columns: list[str], rows: list[dict]) -> str:
    preview_rows = rows[:20]
    return (
        f"Question: {question}\n"
        f"SQL executed: {sql}\n"
        f"Columns: {columns}\n"
        f"Result rows (showing up to 20 of {len(rows)}): {preview_rows}\n\n"
        "Explain this result to the business user."
    )
