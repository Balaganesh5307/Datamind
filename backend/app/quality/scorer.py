from typing import Any

import pandas as pd

from app.quality.detectors import (
    detect_duplicates,
    detect_format_problems,
    detect_inconsistent_categories,
    detect_missing_values,
    detect_numeric_outliers,
)
from app.quality.profiler import (
    is_mostly_date_text,
    is_mostly_numeric_text,
    load_quality_config,
    profile_dataframe,
)


def _count_invalid_cells(df: pd.DataFrame) -> int:
    """Count non-null values that fail to parse in mostly-numeric or mostly-date columns."""
    invalid_count = 0
    for col in df.columns:
        series = df[col]
        if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            continue
        if pd.api.types.is_datetime64_any_dtype(series):
            continue

        mostly_num, parsed_num = is_mostly_numeric_text(series)
        if mostly_num:
            invalid_count += int(parsed_num.isna().sum())
            continue

        mostly_date, parsed_date = is_mostly_date_text(series)
        if mostly_date:
            invalid_count += int(parsed_date.isna().sum())

    return invalid_count


def compute_quality_report(
    df: pd.DataFrame,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run profiling, all detectors, and compute weighted quality scores."""
    cfg = config if config is not None else load_quality_config()
    weights = cfg["weights"]
    thresholds = cfg["thresholds"]

    profile = profile_dataframe(df)

    missing_issues = detect_missing_values(df)
    duplicate_issues = detect_duplicates(df)
    outlier_issues = detect_numeric_outliers(
        df,
        iqr_multiplier=float(thresholds.get("iqr_multiplier", 1.5)),
        zscore_cutoff=float(thresholds.get("zscore_cutoff", 3.0)),
    )
    format_issues = detect_format_problems(df)
    consistency_issues = detect_inconsistent_categories(df)

    all_issues = (
        missing_issues
        + duplicate_issues
        + outlier_issues
        + format_issues
        + consistency_issues
    )

    row_count = profile["row_count"]
    column_count = profile["column_count"]
    total_cells = row_count * column_count
    missing_cells = sum(col["missing_count"] for col in profile["columns"])
    duplicate_rows = profile["duplicate_row_count"]

    completeness = 1.0 - (missing_cells / total_cells) if total_cells > 0 else 1.0
    uniqueness = 1.0 - (duplicate_rows / row_count) if row_count > 0 else 1.0

    non_null_cells = total_cells - missing_cells
    invalid_cells = _count_invalid_cells(df)
    validity = 1.0 - (invalid_cells / non_null_cells) if non_null_cells > 0 else 1.0

    categorical_cols = [
        c["name"] for c in profile["columns"] if c["inferred_type"] == "categorical"
    ]
    inconsistent_cols = {
        issue["column"] for issue in consistency_issues if issue.get("column")
    }
    consistency = (
        1.0 - (len(inconsistent_cols) / len(categorical_cols))
        if len(categorical_cols) > 0
        else 1.0
    )

    overall_score = (
        float(weights["completeness"]) * completeness
        + float(weights["uniqueness"]) * uniqueness
        + float(weights["validity"]) * validity
        + float(weights["consistency"]) * consistency
    )
    overall_score = max(0.0, min(1.0, round(overall_score, 6)))

    metrics_detail = {
        "completeness": {
            "score": round(completeness, 6),
            "weight": float(weights["completeness"]),
            "formula": "1 - (missing cells / total cells)",
            "details": f"{missing_cells} missing / {total_cells} total cells",
        },
        "uniqueness": {
            "score": round(uniqueness, 6),
            "weight": float(weights["uniqueness"]),
            "formula": "1 - (duplicate rows / total rows)",
            "details": f"{duplicate_rows} duplicate / {row_count} total rows",
        },
        "validity": {
            "score": round(validity, 6),
            "weight": float(weights["validity"]),
            "formula": "1 - (invalid cells / non-null cells)",
            "details": f"{invalid_cells} invalid / {non_null_cells} non-null cells",
        },
        "consistency": {
            "score": round(consistency, 6),
            "weight": float(weights["consistency"]),
            "formula": "1 - (columns with spelling variants / categorical columns)",
            "details": f"{len(inconsistent_cols)} inconsistent / {len(categorical_cols)} categorical columns",
        },
    }

    return {
        "overall_score": overall_score,
        "metrics_json": {
            "metrics": metrics_detail,
            "profile": profile,
        },
        "issues_json": all_issues,
        "config_json": cfg,
    }
