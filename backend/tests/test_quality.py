"""Unit tests for Phase 2 profiler, detectors, and quality scorer.

Fixture: tests/fixtures/planted_issues.csv (12 rows x 5 columns = 60 cells)
Planted issues:
- Missing values: 2 total (1 in 'amount_text' row 5, 1 in 'order_date' row 6)
- Exact duplicate rows: 1 (row 10 duplicates row 9)
- Duplicate ID values in 'order_id': 1 (value 10 at row 10)
- Numeric outliers in 'score': 1 IQR outlier and 1 Z-score outlier (value 1000 at row 11)
- Numbers stored as text in 'amount_text': 10 valid numeric strings, 1 invalid ('bad_num' at row 3)
- Dates stored as text in 'order_date': 10 valid date strings, 1 invalid ('not_a_date' at row 4)
- Inconsistent categories in 'region': 3 affected rows ('North', 'north', ' North ' at rows 0, 1, 2)
"""

from pathlib import Path
import pandas as pd
import pytest

from app.quality.detectors import (
    detect_duplicates,
    detect_format_problems,
    detect_inconsistent_categories,
    detect_missing_values,
    detect_numeric_outliers,
)
from app.quality.profiler import load_quality_config, profile_dataframe
from app.quality.scorer import compute_quality_report

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "planted_issues.csv"


@pytest.fixture
def planted_df() -> pd.DataFrame:
    return pd.read_csv(FIXTURE_PATH)


def test_profiler_counts_and_numeric_stats(planted_df: pd.DataFrame):
    profile = profile_dataframe(planted_df)
    assert profile["row_count"] == 12
    assert profile["column_count"] == 5
    assert profile["duplicate_row_count"] == 1

    cols = {c["name"]: c for c in profile["columns"]}
    assert cols["order_id"]["inferred_type"] == "numeric"
    assert cols["region"]["inferred_type"] == "categorical"
    assert cols["amount_text"]["inferred_type"] == "numeric_text"
    assert cols["order_date"]["inferred_type"] == "datetime_text"
    assert cols["score"]["min"] == 10.0
    assert cols["score"]["max"] == 1000.0
    assert cols["score"]["median"] == 11.0


def test_detect_missing_values(planted_df: pd.DataFrame):
    issues = detect_missing_values(planted_df)
    by_col = {i["column"]: i for i in issues}
    assert set(by_col.keys()) == {"amount_text", "order_date"}
    assert by_col["amount_text"]["count"] == 1
    assert by_col["amount_text"]["example_rows"] == [5]
    assert by_col["order_date"]["count"] == 1
    assert by_col["order_date"]["example_rows"] == [6]


def test_detect_duplicates(planted_df: pd.DataFrame):
    issues = detect_duplicates(planted_df)
    by_type = {i["issue_type"]: i for i in issues}
    assert by_type["exact_duplicate_rows"]["count"] == 1
    assert by_type["exact_duplicate_rows"]["example_rows"] == [10]
    assert by_type["duplicate_id_values"]["column"] == "order_id"
    assert by_type["duplicate_id_values"]["count"] == 1
    assert by_type["duplicate_id_values"]["example_rows"] == [10]


def test_detect_numeric_outliers(planted_df: pd.DataFrame):
    issues = detect_numeric_outliers(planted_df, iqr_multiplier=1.5, zscore_cutoff=3.0)
    score_issues = [i for i in issues if i["column"] == "score"]
    by_type = {i["issue_type"]: i for i in score_issues}
    assert by_type["outlier_iqr"]["count"] == 1
    assert by_type["outlier_iqr"]["example_rows"] == [11]
    assert by_type["outlier_zscore"]["count"] == 1
    assert by_type["outlier_zscore"]["example_rows"] == [11]


def test_detect_format_problems(planted_df: pd.DataFrame):
    issues = detect_format_problems(planted_df)
    by_type = {i["issue_type"]: i for i in issues}
    assert by_type["numbers_stored_as_text"]["column"] == "amount_text"
    assert by_type["numbers_stored_as_text"]["count"] == 10
    assert by_type["dates_stored_as_text"]["column"] == "order_date"
    assert by_type["dates_stored_as_text"]["count"] == 10


def test_detect_inconsistent_categories(planted_df: pd.DataFrame):
    issues = detect_inconsistent_categories(planted_df)
    assert len(issues) == 1
    assert issues[0]["column"] == "region"
    assert issues[0]["count"] == 3
    assert issues[0]["example_rows"] == [0, 1, 2]


def test_scorer_matches_hand_calculation_and_respects_config(planted_df: pd.DataFrame):
    cfg = load_quality_config()
    report = compute_quality_report(planted_df, config=cfg)
    metrics = report["metrics_json"]["metrics"]

    expected_completeness = 58 / 60
    expected_uniqueness = 11 / 12
    expected_validity = 56 / 58
    expected_consistency = 0.0
    expected_overall = (
        0.35 * expected_completeness
        + 0.20 * expected_uniqueness
        + 0.25 * expected_validity
        + 0.20 * expected_consistency
    )

    assert metrics["completeness"]["score"] == pytest.approx(expected_completeness, abs=1e-5)
    assert metrics["uniqueness"]["score"] == pytest.approx(expected_uniqueness, abs=1e-5)
    assert metrics["validity"]["score"] == pytest.approx(expected_validity, abs=1e-5)
    assert metrics["consistency"]["score"] == pytest.approx(expected_consistency, abs=1e-5)
    assert report["overall_score"] == pytest.approx(expected_overall, abs=1e-5)

    # Changing weights must change the overall score
    custom_cfg = {
        "weights": {
            "completeness": 0.55,
            "uniqueness": 0.20,
            "validity": 0.25,
            "consistency": 0.0,
        },
        "thresholds": cfg["thresholds"],
    }
    custom_report = compute_quality_report(planted_df, config=custom_cfg)
    assert custom_report["overall_score"] != report["overall_score"]
