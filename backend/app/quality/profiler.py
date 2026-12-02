import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

CONFIG_PATH = Path(__file__).resolve().parent / "quality_config.json"


def load_quality_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load quality weights and thresholds from quality_config.json at runtime."""
    path = config_path or CONFIG_PATH
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _clean_float(val: Any) -> float | None:
    if val is None or pd.isna(val):
        return None
    f = float(val)
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, 6)


def is_mostly_numeric_text(series: pd.Series) -> tuple[bool, pd.Series]:
    """Return (is_mostly_numeric, parsed_numeric_series) for an object/string series."""
    non_null = series.dropna().astype(str).str.strip()
    if len(non_null) == 0:
        return False, pd.Series(dtype="float64")
    parsed = pd.to_numeric(non_null, errors="coerce")
    valid_ratio = float(parsed.notna().sum()) / float(len(non_null))
    return valid_ratio >= 0.5 and int(parsed.notna().sum()) > 0, parsed


def is_mostly_date_text(series: pd.Series) -> tuple[bool, pd.Series]:
    """Return (is_mostly_date, parsed_datetime_series) for an object/string series."""
    non_null = series.dropna().astype(str).str.strip()
    if len(non_null) == 0:
        return False, pd.Series(dtype="datetime64[ns]")
    parsed = pd.to_datetime(non_null, errors="coerce", format="mixed")
    valid_ratio = float(parsed.notna().sum()) / float(len(non_null))
    return valid_ratio >= 0.5 and int(parsed.notna().sum()) > 0, parsed


def infer_column_type(series: pd.Series) -> str:
    """Infer a semantic column type for profiling and quality scoring."""
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"

    non_null = series.dropna()
    if len(non_null) == 0:
        return "text"

    mostly_num, _ = is_mostly_numeric_text(series)
    if mostly_num:
        return "numeric_text"

    mostly_date, _ = is_mostly_date_text(series)
    if mostly_date:
        return "datetime_text"

    unique_count = int(non_null.nunique())
    if unique_count <= max(20, int(0.5 * len(non_null))):
        return "categorical"
    return "text"


def profile_dataframe(df: pd.DataFrame) -> dict[str, Any]:
    """Compute dataset-level and per-column profile statistics."""
    row_count = int(len(df))
    column_count = int(len(df.columns))
    duplicate_row_count = int(df.duplicated(keep="first").sum())

    columns_profile: list[dict[str, Any]] = []
    for col in df.columns:
        series = df[col]
        inferred_type = infer_column_type(series)
        missing_count = int(series.isna().sum())
        unique_count = int(series.nunique(dropna=True))

        col_info: dict[str, Any] = {
            "name": str(col),
            "dtype": str(series.dtype),
            "inferred_type": inferred_type,
            "unique_count": unique_count,
            "missing_count": missing_count,
            "min": None,
            "max": None,
            "mean": None,
            "median": None,
        }

        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            non_null = series.dropna()
            if len(non_null) > 0:
                col_info["min"] = _clean_float(non_null.min())
                col_info["max"] = _clean_float(non_null.max())
                col_info["mean"] = _clean_float(non_null.mean())
                col_info["median"] = _clean_float(non_null.median())

        columns_profile.append(col_info)

    return {
        "row_count": row_count,
        "column_count": column_count,
        "duplicate_row_count": duplicate_row_count,
        "columns": columns_profile,
    }
