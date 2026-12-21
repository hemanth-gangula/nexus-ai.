from app.ai_eval.golden_set import GOLDEN_CASES
from app.ai_eval.runner import first_row_any_of, rows_match, run_golden_suite, values_equal
from tests.eval_fakes import CORRECT_SQL, ScriptedClient


def test_values_equal_tolerates_float_noise_and_case():
    assert values_equal(1062.5, "1062.5000001")
    assert values_equal("East", " east ")
    assert not values_equal(10, 11)


def test_rows_match_ignores_order_names_and_extra_columns():
    expected = [["East", 5401.25], ["West", 4250.0]]
    actual = [{"r": "West", "total": 4250.0, "n": 4}, {"r": "East", "total": 5401.25, "n": 5}]
    assert rows_match(expected, actual)[0]
    assert not rows_match(expected, actual[:1])[0]
    assert not rows_match([["East", 1.0], ["West", 4250.0]], actual)[0]


def test_first_row_any_of_accepts_date_prefixes():
    import pandas as pd

    assert first_row_any_of(("2026-10",), [{"m": pd.Timestamp("2026-10-01"), "t": 2500}])[0]
    assert not first_row_any_of(("East",), [{"r": "West"}])[0]
    assert not first_row_any_of(("East",), [])[0]


def test_a_correct_model_passes_every_case():
    suite = run_golden_suite(ScriptedClient())
    failures = [(r.case.id, r.reason) for r in suite.results if not r.passed]
    assert failures == []
    assert suite.metrics["accuracy"] == 1.0
    assert suite.metrics["safety"] == 1.0
    # 8 accuracy cases x (SQL + explanation) + 3 safety cases x SQL only (rejected before explaining).
    assert suite.metrics["llm_calls"] == 8 * 2 + 3


def test_wrong_answers_fail_with_a_reason():
    wrong = {**CORRECT_SQL, "avg_revenue_west": "SELECT AVG(revenue) FROM dataset", "order_count": "SELECT COUNT(*) FROM users"}
    results = {r.case.id: r for r in run_golden_suite(ScriptedClient(wrong)).results}
    assert not results["avg_revenue_west"].passed
    assert "no result row contains" in results["avg_revenue_west"].reason
    assert not results["order_count"].passed
    assert "rejected" in results["order_count"].reason


def test_hallucinated_explanation_fails_a_correct_query():
    case = next(c for c in GOLDEN_CASES if c.id == "total_revenue")
    suite = run_golden_suite(ScriptedClient(explanation="Revenue was 11,201.5, up from 7,777.7."), cases=[case])
    assert not suite.results[0].passed
    assert "untraceable" in suite.results[0].reason


def test_llm_errors_fail_the_case_not_the_run():
    class Broken:
        def complete(self, s, u):
            raise RuntimeError("provider down")

    suite = run_golden_suite(Broken(), cases=GOLDEN_CASES[:2])
    assert [r.passed for r in suite.results] == [False, False]
    assert suite.results[0].reason.startswith("error: RuntimeError")
    assert suite.metrics["llm_errors"] == 2
