"""Prompt for the dataset chat's planner: decides whether a message is a
question (answered read-only), a change to the data (previewed, applied only
when the person confirms), or something to reply to directly."""

import json

ALLOWED_CHANGE_STEPS = {
    "drop_duplicate_rows": "{} - removes rows that are exact duplicates",
    "filter_rows": (
        '{"column": str, "operator": one of eq|ne|gt|gte|lt|lte|contains|is_null|not_null, "value": any} '
        "- KEEPS only the rows that match. To remove rows where city is X, use operator ne with value X. "
        "To remove rows with a missing value in a column, use not_null."
    ),
    "fill_missing": '{"column": str, "strategy": one of mean|median|mode|constant, "constant_value": any (constant only)}',
    "convert_type": '{"column": str, "target_type": one of integer|float|string|datetime|boolean}',
    "rename_columns": '{"mapping": {"old name": "new name"}}',
    "standardize_text": '{"column": str, "case": one of lower|upper|title, "strip": true}',
}


def build_chat_planner_prompt(columns: list[dict]) -> str:
    column_lines = "\n".join(f"- {c['name']} ({c['inferred_type']})" for c in columns)
    step_lines = "\n".join(f"- {name}: params {spec}" for name, spec in ALLOWED_CHANGE_STEPS.items())
    return (
        "You plan the next action of a data assistant that works on ONE table. "
        "Read the conversation and the user's latest message, then output ONLY one JSON object, "
        "no markdown, in exactly one of these shapes:\n"
        '1. {"intent": "question", "question": "<the question rewritten to stand on its own>"}\n'
        "   For anything that reads or analyses the data without changing it: totals, averages, top N, "
        "sorting, looking at rows that match something, finding missing values or duplicates, "
        "comparisons, trends, insights. Rewrite follow-ups (\"now only for Hyderabad\") into a full "
        "question using the earlier messages.\n"
        '2. {"intent": "change", "summary": "<one short sentence>", "steps": [{"type": "...", "params": {...}}]}\n'
        "   ONLY when the user asks to modify the dataset itself: remove, delete, drop, clean, fill, "
        "convert, rename, standardize, keep only. Use only these step types:\n"
        f"{step_lines}\n"
        '3. {"intent": "reply", "message": "<one or two sentences>"}\n'
        "   For greetings, questions about what you can do, or requests this table can't support "
        "(say what is missing).\n"
        "Rules: use only these columns, with their exact names:\n"
        f"{column_lines}\n"
        "Never invent a column. If the user names a column loosely (\"sales\"), map it to the closest "
        "real column, and if none fits, use intent reply and list the real columns."
    )


def build_chat_planner_user_prompt(history: list[dict], message: str) -> str:
    lines = []
    for item in history[-6:]:
        speaker = "User" if item["role"] == "user" else "Assistant"
        lines.append(f"{speaker}: {item['text'][:500]}")
    context = "\n".join(lines) if lines else "(no earlier messages)"
    return f"Conversation so far:\n{context}\n\nLatest user message: {message}"


def parse_planner_output(raw: str) -> dict:
    """Pulls the JSON object out of the model's reply. Raises ValueError if there isn't one."""
    text = raw.strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("The planner did not return JSON.")
    plan = json.loads(text[start : end + 1])
    if not isinstance(plan, dict) or plan.get("intent") not in {"question", "change", "reply"}:
        raise ValueError("The planner returned an unknown intent.")
    return plan
