import re
from typing import Any

import pandas as pd

from app.quality.profiler import is_mostly_date_text, is_mostly_numeric_text

MAX_EXAMPLES = 5
ID_COLUMN_PATTERN = re.compile(r"(^id$|_id$|id$|_code$|code$|_number$|number$)", re.IGNORECASE)


def _example_indices(mask: pd.Series) -> list[int]:
    return [int(idx) for idx in mask.index[mask].tolist()[:MAX_EXAMPLES]]


def detect_missing_values(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Detect missing values per column."""
    issues: list[dict[str, Any]] = []
    for col in df.columns:
        mask = df[col].isna()
        count = int(mask.sum())
        if count > 0:
            issues.append(
                {
                    "issue_type": "missing_values",
                    "column": str(col),
                    "count": count,
                    "example_rows": _example_indices(mask),
                    "details": f"{count} missing value(s) in column '{col}'.",
                }
            )
    return issues


def detect_duplicates(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Detect exact duplicate rows and duplicate values in ID-like columns."""
    issues: list[dict[str, Any]] = []

    dup_row_mask = df.duplicated(keep="first")
    dup_row_count = int(dup_row_mask.sum())
    if dup_row_count > 0:
        issues.append(
            {
                "issue_type": "exact_duplicate_rows",
                "column": None,
                "count": dup_row_count,
                "example_rows": _example_indices(dup_row_mask),
                "details": f"{dup_row_count} exact duplicate row(s) detected.",
            }
        )

    for col in df.columns:
        col_name = str(col)
        if not ID_COLUMN_PATTERN.search(col_name):
            continue
        series = df[col]
        dup_id_mask = series.notna() & series.duplicated(keep="first")
        dup_id_count = int(dup_id_mask.sum())
        if dup_id_count > 0:
            issues.append(
                {
                    "issue_type": "duplicate_id_values",
                    "column": col_name,
                    "count": dup_id_count,
                    "example_rows": _example_indices(dup_id_mask),
                    "details": f"{dup_id_count} duplicate value(s) in ID-like column '{col_name}'.",
                }
            )

    return issues


def detect_numeric_outliers(
    df: pd.DataFrame,
    iqr_multiplier: float = 1.5,
    zscore_cutoff: float = 3.0,
) -> list[dict[str, Any]]:
    """Flag numeric outliers using IQR and Z-score (read-only; never modifies data)."""
    issues: list[dict[str, Any]] = []

    for col in df.columns:
        series = df[col]
        if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            continue

        non_null = series.dropna()
        if len(non_null) < 4:
            continue

        # IQR detection
        q1 = float(non_null.quantile(0.25))
        q3 = float(non_null.quantile(0.75))
        iqr = q3 - q1
        if iqr > 0:
            lower = q1 - iqr_multiplier * iqr
            upper = q3 + iqr_multiplier * iqr
            iqr_mask = (non_null < lower) | (non_null > upper)
            iqr_count = int(iqr_mask.sum())
            if iqr_count > 0:
                issues.append(
                    {
                        "issue_type": "outlier_iqr",
                        "column": str(col),
                        "count": iqr_count,
                        "example_rows": _example_indices(iqr_mask),
                        "details": (
                            f"{iqr_count} IQR outlier(s) outside [{lower:.2f}, {upper:.2f}] "
                            f"in '{col}'."
                        ),
                    }
                )

        # Z-score detection
        std = float(non_null.std(ddof=1))
        if std > 0:
            mean = float(non_null.mean())
            z_scores = (non_null - mean).abs() / std
            z_mask = z_scores > zscore_cutoff
            z_count = int(z_mask.sum())
            if z_count > 0:
                issues.append(
                    {
                        "issue_type": "outlier_zscore",
                        "column": str(col),
                        "count": z_count,
                        "example_rows": _example_indices(z_mask),
                        "details": f"{z_count} Z-score outlier(s) (|z| > {zscore_cutoff}) in '{col}'.",
                    }
                )

    return issues


def detect_format_problems(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Detect numbers stored as text and dates stored as text."""
    issues: list[dict[str, Any]] = []

    for col in df.columns:
        series = df[col]
        if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            continue
        if pd.api.types.is_datetime64_any_dtype(series):
            continue

        mostly_num, parsed_num = is_mostly_numeric_text(series)
        if mostly_num:
            valid_mask = parsed_num.notna()
            count = int(valid_mask.sum())
            issues.append(
                {
                    "issue_type": "numbers_stored_as_text",
                    "column": str(col),
                    "count": count,
                    "example_rows": _example_indices(valid_mask),
                    "details": f"{count} numeric value(s) stored as text in '{col}'.",
                }
            )
            continue

        mostly_date, parsed_date = is_mostly_date_text(series)
        if mostly_date:
            valid_mask = parsed_date.notna()
            count = int(valid_mask.sum())
            issues.append(
                {
                    "issue_type": "dates_stored_as_text",
                    "column": str(col),
                    "count": count,
                    "example_rows": _example_indices(valid_mask),
                    "details": f"{count} date value(s) stored as text in '{col}'.",
                }
            )

    return issues


def detect_inconsistent_categories(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Detect categorical spelling variants differing only by case or whitespace."""
    issues: list[dict[str, Any]] = []

    for col in df.columns:
        series = df[col]
        if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            continue
        if pd.api.types.is_datetime64_any_dtype(series):
            continue

        mostly_num, _ = is_mostly_numeric_text(series)
        if mostly_num:
            continue
        mostly_date, _ = is_mostly_date_text(series)
        if mostly_date:
            continue

        non_null = series.dropna().astype(str)
        if len(non_null) == 0:
            continue

        if int(non_null.nunique()) > max(20, int(0.5 * len(non_null))):
            continue

        normalized = non_null.apply(lambda v: re.sub(r"\s+", " ", v.strip()).lower())
        norm_to_raw: dict[str, set[str]] = {}
        for raw_val, norm_val in zip(non_null.tolist(), normalized.tolist()):
            norm_to_raw.setdefault(norm_val, set()).add(raw_val)

        variant_norms = {k for k, v in norm_to_raw.items() if len(v) > 1}
        if not variant_norms:
            continue

        affected_mask = normalized.isin(variant_norms)
        affected_count = int(affected_mask.sum())
        sample_groups = [
            ", ".join(sorted(repr(x) for x in norm_to_raw[k]))
            for k in sorted(variant_norms)[:3]
        ]
        issues.append(
            {
                "issue_type": "inconsistent_categories",
                "column": str(col),
                "count": affected_count,
                "example_rows": _example_indices(affected_mask),
                "details": f"Spelling variants in '{col}': {'; '.join(sample_groups)}.",
            }
        )

    return issues
