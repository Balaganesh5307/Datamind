import json
import pandas as pd

from app.analyst.service import run_analysis_question
from app.llm.client import FakeLLMClient
from app.verification.evidence import build_evidence
from app.verification.numbers import check_numbers_in_answer
from app.verification.percent import check_percentage_change
from app.verification.recompute import run_independent_recomputation
from app.verification.spec import AnalysisSpec
from app.verification.status import combine_verification_checks


# --- numbers.py ---


def test_numbers_matching_indian_currency_percent_and_ignored_tokens():
    answer = (
        "1. In 2026-01-15, top 5 sales were $1,23,456.78, "
        "a 25% share, and net loss was -42.50."
    )
    rows = [{"total": 123456.78, "share": 0.25, "loss": -42.5}]
    res = check_numbers_in_answer(answer, rows)
    assert res["status"] == "pass"
    assert res["checked_count"] == 3


def test_numbers_corrupted_number_fails():
    answer = "Total sales was $999.00."
    rows = [{"total": 350.0}]
    res = check_numbers_in_answer(answer, rows)
    assert res["status"] == "fail"
    assert res["items"][0]["passed"] is False


# --- percent.py ---


def test_percent_change_matching_and_mismatch_and_not_checkable():
    rows = [{"old_sales": 100.0, "new_sales": 125.0}]
    ok = check_percentage_change("Sales increased by 25.0%.", rows)
    assert ok["status"] == "pass"
    assert ok["computed_pct"] == 25.0

    mismatch = check_percentage_change("Sales increased by 40.0%.", rows)
    assert mismatch["status"] == "fail"

    ambiguous = check_percentage_change("Sales increased by 25%.", [{"a": 1, "b": 2, "c": 3}])
    assert ambiguous["status"] == "not_checkable"


# --- recompute.py ---


def test_recompute_matching_corrupted_and_unsupported():
    df = pd.DataFrame(
        {
            "region": ["North", "South", "North"],
            "sales": [100.0, 250.0, 50.0],
        }
    )
    spec = AnalysisSpec(supported=True, operation="sum", column="sales", group_by="region")

    ok = run_independent_recomputation(
        df,
        spec,
        [{"region": "South", "total": 250.0}, {"region": "North", "total": 150.0}],
    )
    assert ok["status"] == "pass"

    corrupted = run_independent_recomputation(
        df,
        spec,
        [{"region": "South", "total": 999.0}, {"region": "North", "total": 150.0}],
    )
    assert corrupted["status"] == "fail"

    unsupported = run_independent_recomputation(
        df,
        AnalysisSpec(supported=False, reason="Ratio not supported"),
        [{"ratio": 0.5}],
    )
    assert unsupported["status"] == "unsupported"


# --- status.py ---


def test_status_combination_rules():
    st1, _ = combine_verification_checks(
        {"status": "pass"}, {"status": "not_applicable"}, {"status": "pass"}
    )
    assert st1 == "verified"

    st2, _ = combine_verification_checks(
        {"status": "pass"}, {"status": "not_applicable"}, {"status": "unsupported"}
    )
    assert st2 == "partially_verified"

    st3, _ = combine_verification_checks(
        {"status": "pass"}, {"status": "not_checkable"}, {"status": "pass"}
    )
    assert st3 == "partially_verified"

    st4, _ = combine_verification_checks(
        {"status": "fail"}, {"status": "not_applicable"}, {"status": "pass"}
    )
    assert st4 == "failed"


# --- evidence.py ---


def test_evidence_built_deterministically_from_sql():
    sql = "SELECT region, SUM(sales) AS total_sales FROM ds_test WHERE order_date >= '2026-01-01' GROUP BY region"
    ev = build_evidence(
        run_id="run-123",
        dataset_name="Sales",
        version_no=2,
        validated_sql=sql,
        result_columns=["region", "total_sales"],
        row_count=2,
        truncated=False,
    )
    assert ev["execution_id"] == "run-123"
    assert ev["dataset_name"] == "Sales"
    assert ev["dataset_version"] == 2
    assert ev["tables"] == ["ds_test"]
    assert set(ev["columns_used"]) == {"region", "sales", "order_date"}
    assert any("SUM" in a.upper() for a in ev["aggregate_operations"])
    assert ev["group_by"] == ["region"]
    assert ev["date_range"] is not None
    assert "SUM" in ev["formula_description"].upper()


# --- Service end-to-end with Fault Injection & Unsupported ---

CSV_BYTES = b"region,sales\nNorth,100\nSouth,250\n"
SCHEMA = [{"name": "region", "dtype": "object"}, {"name": "sales", "dtype": "int64"}]
SAMPLES = [{"region": "North", "sales": 100}, {"region": "South", "sales": 250}]


def test_service_verified_fault_injection_and_unsupported():
    spec_json = json.dumps({"supported": True, "operation": "sum", "column": "sales"})

    # 1. Verified
    fake_ok = FakeLLMClient(
        responses=[
            "SELECT SUM(sales) AS total_sales FROM ds_test",
            "Total sales is 350.",
            spec_json,
        ]
    )
    res_ok = run_analysis_question(
        llm_client=fake_ok,
        file_bytes=CSV_BYTES,
        filename="sales.csv",
        table_name="ds_test",
        schema_json=SCHEMA,
        sample_rows=SAMPLES,
        question="What is total sales?",
    )
    assert res_ok["verification_status"] == "verified"

    # 2. Fault injection: answer -> number check fails
    fake_ans = FakeLLMClient(
        responses=[
            "SELECT SUM(sales) AS total_sales FROM ds_test",
            "Total sales is 350.",
            spec_json,
        ]
    )
    res_ans = run_analysis_question(
        llm_client=fake_ans,
        file_bytes=CSV_BYTES,
        filename="sales.csv",
        table_name="ds_test",
        schema_json=SCHEMA,
        sample_rows=SAMPLES,
        question="What is total sales?",
        fault_injection="answer",
    )
    assert res_ans["verification_status"] == "failed"
    assert res_ans["verification_json"]["checks"]["number_check"]["status"] == "fail"

    # 3. Fault injection: result -> independent recomputation fails
    fake_res = FakeLLMClient(
        responses=[
            "SELECT SUM(sales) AS total_sales FROM ds_test",
            "Total sales is 350.",
            spec_json,
        ]
    )
    res_corrupt = run_analysis_question(
        llm_client=fake_res,
        file_bytes=CSV_BYTES,
        filename="sales.csv",
        table_name="ds_test",
        schema_json=SCHEMA,
        sample_rows=SAMPLES,
        question="What is total sales?",
        fault_injection="result",
    )
    assert res_corrupt["verification_status"] == "failed"
    assert res_corrupt["verification_json"]["checks"]["independent_recomputation"]["status"] == "fail"

    # 4. Unsupported spec -> partially_verified
    fake_unsup = FakeLLMClient(
        responses=[
            "SELECT SUM(sales) AS total_sales FROM ds_test",
            "Total sales is 350.",
            json.dumps({"supported": False, "reason": "Complex question"}),
        ]
    )
    res_unsup = run_analysis_question(
        llm_client=fake_unsup,
        file_bytes=CSV_BYTES,
        filename="sales.csv",
        table_name="ds_test",
        schema_json=SCHEMA,
        sample_rows=SAMPLES,
        question="Why is total sales 350?",
    )
    assert res_unsup["verification_status"] == "partially_verified"
    assert any(
        "not proven causes" in n
        for n in res_unsup["verification_json"]["uncertainty_notes"]
    )
