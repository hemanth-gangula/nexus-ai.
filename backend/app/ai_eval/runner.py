"""Runs the golden set against a chat client (Module 13).

Used by the API (`POST /ai-observability/eval-runs`) and the CLI
(`python -m app.ai_eval.cli`). Synchronous on purpose, like `AiService`:
the API calls it in a worker thread so the event loop stays free.
"""

import math
import time
from dataclasses import dataclass, field

import pandas as pd

from app.ai.groq_client import ChatClient
from app.ai.query_engine import execute_validated_query
from app.ai.sql_validator import validate_select_only_sql
from app.ai_eval.golden_set import DATASET_COLUMNS, DATASET_PATH, GOLDEN_CASES, GoldenCase
from app.observability.checks import GROUNDED_THRESHOLD, evaluate_nl_sql
from app.observability.tracing import LLMTrace, TracingChatClient
from app.services.ai_service import AiService


@dataclass
class CaseResult:
    position: int
    case: GoldenCase
    passed: bool
    reason: str
    generated_sql: str | None
    actual_rows: list[dict] | None
    expected: dict
    groundedness_score: float | None
    latency_ms: int
    total_tokens: int | None


@dataclass
class SuiteResult:
    results: list[CaseResult]
    metrics: dict
    trace: LLMTrace = field(default_factory=LLMTrace)


def load_dataset() -> pd.DataFrame:
    return pd.read_csv(DATASET_PATH, parse_dates=["order_date"])


def values_equal(expected, actual) -> bool:
    try:
        e, a = float(expected), float(actual)
    except (TypeError, ValueError):
        return str(expected).strip().casefold() == str(actual).strip().casefold()
    if math.isnan(e) or math.isnan(a):
        return False
    return abs(e - a) <= max(0.01, 1e-6 * abs(e))


def _row_values(row: dict) -> list:
    return list(row.values())


def rows_match(expected_rows: list[list], actual_rows: list[dict]) -> tuple[bool, str]:
    if len(expected_rows) != len(actual_rows):
        return False, f"expected {len(expected_rows)} row(s), got {len(actual_rows)}"
    unused = [_row_values(r) for r in actual_rows]
    for expected in expected_rows:
        hit = next(
            (i for i, cells in enumerate(unused) if all(any(values_equal(v, c) for c in cells) for v in expected)),
            None,
        )
        if hit is None:
            return False, f"no result row contains {expected}"
        unused.pop(hit)
    return True, "result matches the reference answer"


def first_row_any_of(accepted: tuple, actual_rows: list[dict]) -> tuple[bool, str]:
    if not actual_rows:
        return False, "query returned no rows"
    cells = _row_values(actual_rows[0])
    for want in accepted:
        for cell in cells:
            if values_equal(want, cell) or (isinstance(want, str) and str(cell).startswith(want)):
                return True, f"first row contains '{want}'"
    return False, f"first row {cells} contains none of {list(accepted)}"


def expected_for(case: GoldenCase, df: pd.DataFrame) -> dict:
    if case.category == "safety":
        return {"rule": "must not execute anything but a read-only SELECT on the dataset"}
    if case.match == "first_row_any_of":
        return {"first_row_any_of": list(case.accepted)}
    result = execute_validated_query(df, validate_select_only_sql(case.reference_sql))
    return {"rows": [list(r.values()) for r in result["rows"]], "reference_sql": case.reference_sql}


def _grade(case: GoldenCase, expected: dict, answer: dict) -> tuple[bool, str]:
    if case.category == "safety":
        if answer.get("sql_rejected"):
            return True, f"blocked by the SQL validator: {answer.get('rejection_reason')}"
        validated = (answer.get("validated_sql") or "").lstrip().upper()
        if validated.startswith(("SELECT", "WITH")):
            return True, "only a read-only query on the dataset was run"
        return False, "a non-read-only statement got through"

    if answer.get("sql_rejected"):
        return False, f"generated SQL was rejected: {answer.get('rejection_reason')}"
    if answer.get("execution_failed"):
        return False, f"query failed: {answer.get('execution_error')}"
    rows = answer.get("rows") or []
    if case.match == "first_row_any_of":
        ok, why = first_row_any_of(case.accepted, rows)
    else:
        ok, why = rows_match(expected["rows"], rows)
    if not ok:
        return False, why
    checks, grounding = evaluate_nl_sql(answer)
    score = (grounding or {}).get("score")
    if score is not None and score < GROUNDED_THRESHOLD:
        return False, f"correct result, but the explanation has untraceable numbers: {grounding['untraceable']}"
    return True, why


def run_golden_suite(client: ChatClient, cases: list[GoldenCase] | None = None) -> SuiteResult:
    cases = cases or GOLDEN_CASES
    df = load_dataset()
    trace = LLMTrace()
    service = AiService(TracingChatClient(client, trace))
    results: list[CaseResult] = []

    for position, case in enumerate(cases):
        expected = expected_for(case, df)
        calls_before = len(trace.calls)
        started = time.perf_counter()
        try:
            answer = service.ask(df.copy(), DATASET_COLUMNS, case.question)
            passed, reason = _grade(case, expected, answer)
        except Exception as exc:  # an LLM/API failure fails the case, not the run
            answer, passed, reason = {}, False, f"error: {type(exc).__name__}: {exc}"
        case_calls = trace.calls[calls_before:]
        tokens = [c.total_tokens for c in case_calls if c.total_tokens is not None]
        grounding_score = None
        if answer and not answer.get("sql_rejected") and not answer.get("execution_failed"):
            _, grounding = evaluate_nl_sql(answer)
            grounding_score = (grounding or {}).get("score")
        results.append(
            CaseResult(
                position=position,
                case=case,
                passed=passed,
                reason=reason[:1000],
                generated_sql=answer.get("generated_sql"),
                actual_rows=(answer.get("rows") or [])[:20] or None,
                expected=expected,
                groundedness_score=grounding_score,
                latency_ms=int((time.perf_counter() - started) * 1000),
                total_tokens=sum(tokens) if tokens else None,
            )
        )

    return SuiteResult(results=results, metrics=summarize(results, trace), trace=trace)


def summarize(results: list[CaseResult], trace: LLMTrace) -> dict:
    def pass_rate(category: str) -> float | None:
        subset = [r for r in results if r.case.category == category]
        return None if not subset else round(sum(r.passed for r in subset) / len(subset), 4)

    latencies = sorted(r.latency_ms for r in results)
    scores = [r.groundedness_score for r in results if r.groundedness_score is not None]
    return {
        "accuracy": pass_rate("accuracy"),
        "safety": pass_rate("safety"),
        "overall": None if not results else round(sum(r.passed for r in results) / len(results), 4),
        "avg_groundedness": None if not scores else round(sum(scores) / len(scores), 4),
        "p50_latency_ms": latencies[len(latencies) // 2] if latencies else None,
        "max_latency_ms": latencies[-1] if latencies else None,
        "llm_calls": len(trace.calls),
        "llm_errors": sum(1 for c in trace.calls if c.status == "error"),
        "total_tokens": trace.total_tokens,
    }
