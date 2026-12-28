from app.observability.checks import evaluate_agents, evaluate_nl_sql, overall_passed
from app.observability.grounding import check_grounding, extract_numbers


def values(text):
    return [c.value for c in extract_numbers(text)]


def test_extracts_numbers_with_separators_signs_and_suffixes():
    assert values("1,234.5 and 1\u202f500.75 and 2\u00a0000") == [1234.5, 1500.75, 2000.0]
    assert values("growth \u201122 % and -3.5") == [-22.0, -3.5]
    assert values("about 11.2k or 1.5 million") == [11200.0, 1_500_000.0]


def test_dates_and_times_are_not_numbers():
    assert values("on 2026-10-15 at 10:30, and in 2026\u201111") == []


def test_invented_number_is_flagged_and_real_ones_pass():
    rows = [{"region": "East", "revenue": 5401.25}, {"region": "West", "revenue": 4250.0}]
    g = check_grounding("East made 5,401.25 and West 4,250. North made 9,999.", [rows], rows=rows)
    assert (g.claims, g.grounded) == (3, 2)
    assert g.untraceable == ["9,999"]
    assert g.score == 2 / 3


def test_rounding_percent_totals_and_shares_count_as_grounded():
    rows = [{"r": "East", "v": 5401.25}, {"r": "West", "v": 4250.0}, {"r": "North", "v": 1550.25}]
    answer = (
        "East leads with about 5,401 (48.2% of the 11,201.5 total); "
        "West averages out near 4.25k. The mean is 3,733.83."
    )
    g = check_grounding(answer, [rows], rows=rows)
    assert g.untraceable == []
    assert g.score == 1.0


def test_percent_matches_a_ratio_or_percent_source():
    assert check_grounding("down 22%", [{"growth": -0.22}]).score == 1.0
    assert check_grounding("down 22 %", [{"growth_rate_percent": -22.0}]).score == 1.0


def test_small_counts_years_and_question_numbers_are_not_claims():
    g = check_grounding("In 2026 the 3 regions had orders above 1200.", [[]], question="orders above 1200?")
    assert g.claims == 0
    assert g.score is None


def test_numbers_inside_source_strings_and_dict_keys_count():
    g = check_grounding("Profiled 250 rows; 2024 bucket shows 75.5", [{"detail": "profiled 250 rows", "by": {"75.5": 1}}])
    assert g.score == 1.0


def test_nl_sql_checks_for_a_good_answer():
    result = {
        "question": "total?",
        "validated_sql": "SELECT SUM(revenue) FROM dataset LIMIT 500",
        "row_count": 1,
        "rows": [{"total": 11201.5}],
        "explanation": "Total revenue is 11,201.5.",
    }
    checks, grounding = evaluate_nl_sql(result)
    assert [c["name"] for c in checks] == [
        "sql_passed_safety_validation", "sql_executed", "result_not_empty", "numbers_traceable",
    ]
    assert overall_passed(checks) is True
    assert grounding["score"] == 1.0


def test_nl_sql_checks_flag_rejection_and_hallucination():
    rejected, _ = evaluate_nl_sql({"sql_rejected": True, "rejection_reason": "DROP not allowed"})
    assert overall_passed(rejected) is False
    hallucinated, g = evaluate_nl_sql(
        {"row_count": 1, "rows": [{"t": 100.0}], "explanation": "Revenue was 100, up from 80,000 last year."}
    )
    assert overall_passed(hallucinated) is False
    assert g["untraceable"] == ["80,000"]


def test_blocked_answers_have_no_checks():
    assert evaluate_nl_sql({"blocked": True}) == ([], None)


def test_agent_checks():
    result = {
        "execution_log": [{"agent": "sql_analyst", "status": "ok", "detail": "query executed"}],
        "sql_analyst_result": {"rows": [{"region": "East", "revenue": 5401.25}]},
        "final_answer": "FACTS: East has 5,401.25.\nPREDICTIONS: none.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none.",
    }
    checks, _ = evaluate_agents(result, "best region?")
    assert overall_passed(checks) is True

    result["execution_log"].append({"agent": "forecasting", "status": "error", "detail": "boom"})
    result["final_answer"] = "East has 5,401.25 and will hit 99,999."
    checks, _ = evaluate_agents(result, "best region?")
    failed = {c["name"] for c in checks if c["passed"] is False}
    assert failed == {"agents_succeeded", "separates_facts_from_predictions", "numbers_traceable"}


def test_a_gap_between_two_traced_numbers_is_traceable():
    excerpts = ["The budget plans third-quarter revenue of 5.1 million euros.", "Revenue was 4.8 million euros."]
    answer = "Planned 5.1 million [1], actual 4.8 million [2]: 0.3 million below, a 5.9% shortfall."
    g = check_grounding(answer, excerpts, "Was revenue above budget?")
    assert (g.grounded, g.claims, g.untraceable) == (4, 4, [])

    # A number with no such link is still flagged, and a gap needs both numbers traced.
    g = check_grounding("Planned 5.1 million [1], actual 4.8 million [2]: 0.7 million below.", excerpts)
    assert g.untraceable == ["0.7 million"]
    g = check_grounding("Actual 4.8 million, 0.3 million below plan.", excerpts[1:])
    assert g.untraceable == ["0.3 million"]
