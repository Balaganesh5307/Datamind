"""Compute period-bucketed metric time series from a dataset using Phase 5 metric logic."""

from typing import Any

import pandas as pd

from app.rootcause.contribution import _compute_period_metric
from app.verification.recompute import _apply_filters
from app.verification.spec import AnalysisSpec, FilterSpec

PERIOD_FREQ_MAP = {
    "day": "D",
    "week": "W-SUN",
    "month": "M",
}


def compute_metric_series(
    df: pd.DataFrame,
    aggregation: str,
    column: str | None,
    filters: list[dict[str, Any]] | None,
    date_column: str,
    granularity: str,
) -> dict[str, Any]:
    """Compute metric values per complete period bucket, detecting partial trailing periods."""
    if date_column not in df.columns:
        raise ValueError(f"Date column '{date_column}' does not exist in dataset.")
    if granularity not in PERIOD_FREQ_MAP:
        raise ValueError(f"Unsupported granularity '{granularity}'.")
    if aggregation != "count" and (not column or column not in df.columns):
        raise ValueError(f"Metric column '{column}' does not exist in dataset.")

    parsed_dates = pd.to_datetime(df[date_column], errors="coerce", format="mixed")
    valid_mask = parsed_dates.notna()
    if not valid_mask.any():
        return {
            "max_date": None,
            "complete_buckets": [],
            "partial_skipped": None,
        }

    # Detect the dataset's own max date (never today's date)
    max_date = parsed_dates[valid_mask].max().date()

    work_df = df[valid_mask].copy()
    work_dates = parsed_dates[valid_mask]
    work_df["_monitor_period"] = work_dates.dt.to_period(PERIOD_FREQ_MAP[granularity])

    # Reuse Phase 5 filter execution
    filter_specs = [FilterSpec.model_validate(f) for f in (filters or [])]
    dummy_spec = AnalysisSpec(
        supported=True,
        operation=aggregation,  # type: ignore[arg-type]
        column=column,
        filters=filter_specs,
    )
    filtered_df = _apply_filters(work_df, dummy_spec)

    # Build buckets for all periods present in the dataset's date range
    all_periods = sorted(work_df["_monitor_period"].unique())
    buckets: list[dict[str, Any]] = []
    for p in all_periods:
        p_start = p.start_time.date()
        p_end = p.end_time.date()
        sub = filtered_df[filtered_df["_monitor_period"] == p]
        val = _compute_period_metric(sub, aggregation, column)
        is_partial = max_date < p_end
        buckets.append(
            {
                "period_start": p_start.isoformat(),
                "period_end": p_end.isoformat(),
                "value": round(float(val), 6) if val is not None else 0.0,
                "row_count": int(len(sub)),
                "is_partial": bool(is_partial),
            }
        )

    complete_buckets = [b for b in buckets if not b["is_partial"]]
    partial_buckets = [b for b in buckets if b["is_partial"]]
    partial_skipped = partial_buckets[-1] if partial_buckets else None

    return {
        "max_date": max_date.isoformat(),
        "complete_buckets": complete_buckets,
        "partial_skipped": partial_skipped,
    }
