"""Automatic quality checks run on every AI answer (Module 13).

Each check is `{"name", "passed", "detail"}`; `passed` is None when the check
doesn't apply (e.g. no numbers to verify). These are recorded with the
interaction and shown next to the answer, so a user sees *why* to trust it
or not, not only the answer itself.
"""

from typing import Any

from app.observability.grounding import check_grounding

GROUNDED_THRESHOLD = 0.9
AGENT_SECTIONS = ("FACTS", "PREDICTIONS", "ASSUMPTIONS", "RECOMMENDATIONS")
AGENT_RESULT_KEYS = (
    "data_engineer_result",
    "sql_analyst_result",
    "business_analyst_result",
    "forecasting_result",
    "rag_research_result",
    "automation_result",
)


def _check(name: str, passed: bool | None, detail: str) -> dict:
    return {"name": name, "passed": passed, "detail": detail}


def _grounding_check(answer: str | None, sources: list[Any], question: str, rows: list[dict] | None = None):
    g = check_grounding(answer, sources, question, rows)
    if g.score is None:
        return _check("numbers_traceable", None, "The answer states no numeric claims to verify."), g
    passed = g.score >= GROUNDED_THRESHOLD
    detail = f"{g.grounded} of {g.claims} numbers in the answer trace back to the data"
    if g.untraceable:
        detail += f"; untraceable: {', '.join(g.untraceable[:5])}"
    return _check("numbers_traceable", passed, detail), g


def evaluate_nl_sql(result: dict) -> tuple[list[dict], dict | None]:
    """Returns (checks, grounding dict or None)."""
    if result.get("blocked"):
        return [], None
    checks = [
        _check(
            "sql_passed_safety_validation",
            not result.get("sql_rejected"),
            result.get("rejection_reason") or "Generated SQL is a single read-only SELECT on the allowed dataset",
        )
    ]
    if result.get("sql_rejected"):
        return checks, None
    checks.append(
        _check("sql_executed", not result.get("execution_failed"), result.get("execution_error") or "Query ran successfully")
    )
    if result.get("execution_failed"):
        return checks, None
    row_count = result.get("row_count") or 0
    checks.append(
        _check(
            "result_not_empty",
            row_count > 0,
            f"{row_count} row(s) returned" if row_count else "The query returned no rows - the answer may be uninformative",
        )
    )
    grounding_check, g = _grounding_check(
        result.get("explanation"), [result.get("rows")], result.get("question", ""), result.get("rows")
    )
    checks.append(grounding_check)
    return checks, g.as_dict()


def evaluate_agents(result: dict, question: str) -> tuple[list[dict], dict | None]:
    if result.get("blocked"):
        return [], None
    log = result.get("execution_log") or []
    errors = [e for e in log if e.get("status") == "error"]
    checks = [
        _check(
            "agents_succeeded",
            not errors,
            "All planned agents ran without errors"
            if not errors
            else "; ".join(f"{e['agent']}: {e['detail']}" for e in errors)[:500],
        )
    ]
    answer = result.get("final_answer") or ""
    upper = answer.upper()
    missing = [s for s in AGENT_SECTIONS if s not in upper]
    checks.append(
        _check(
            "separates_facts_from_predictions",
            not missing,
            "Answer has FACTS / PREDICTIONS / ASSUMPTIONS / RECOMMENDATIONS sections"
            if not missing
            else f"Missing section(s): {', '.join(missing)}",
        )
    )
    sources = [result.get(k) for k in AGENT_RESULT_KEYS if result.get(k) is not None]
    sql_rows = (result.get("sql_analyst_result") or {}).get("rows")
    grounding_check, g = _grounding_check(answer, sources, question, sql_rows)
    checks.append(grounding_check)
    return checks, g.as_dict()


def evaluate_rag(result: dict) -> tuple[list[dict], dict | None]:
    """Checks for a document answer: it cites its sources, every citation
    points at an excerpt the model was actually given, and every number it
    states appears in those excerpts."""
    if result.get("blocked") or result.get("no_excerpts"):
        return [], None
    answer = result.get("answer") or ""
    cited = result.get("cited_excerpts") or []
    invalid = result.get("invalid_citations") or []
    checks = [
        _check(
            "cites_sources",
            bool(cited),
            f"Cites {len(cited)} of {len(result.get('excerpts') or [])} retrieved excerpt(s)"
            if cited
            else "The answer cites no excerpt, so its claims can't be traced to a document",
        ),
        _check(
            "citations_valid",
            not invalid,
            "Every citation points at a retrieved excerpt"
            if not invalid
            else f"Cites excerpt number(s) that were never retrieved: {', '.join(str(n) for n in invalid)}",
        ),
    ]
    excerpt_texts = [e.get("text") for e in result.get("excerpts") or []]
    grounding_check, g = _grounding_check(answer, excerpt_texts, result.get("question", ""))
    checks.append(grounding_check)
    return checks, g.as_dict()


def overall_passed(checks: list[dict]) -> bool | None:
    applicable = [c["passed"] for c in checks if c["passed"] is not None]
    return None if not applicable else all(applicable)
