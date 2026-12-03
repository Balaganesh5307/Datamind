"""Deterministic Pandas contribution analysis for root-cause investigation."""

import re
from typing import Any

import pandas as pd

from app.verification.recompute import _aggregate_series, _apply_filters
from app.verification.spec import AnalysisSpec, FilterSpec

ID_COLUMN_PATTERN = re.compile(
    r"(^id$|_id$|id$|_code$|code$|_number$|number$)", re.IGNORECASE
)
NULL_LABEL = "(NULL)"


def _compute_period_metric(
    df: pd.DataFrame,
    aggregation: str,
    column: str | None,
) -> float | None:
    if len(df) == 0:
        if aggregation in ("sum", "count", "count_distinct"):
            return 0.0
        return None
    if aggregation == "count" and (not column or column == "*"):
        return float(len(df))
    if not column or column not in df.columns:
        raise ValueError(f"Unknown metric column '{column}'.")
    val = _aggregate_series(df[column], aggregation)
    return float(val) if val is not None else (0.0 if aggregation in ("sum", "count", "count_distinct") else None)


def _select_candidate_dimensions(
    combined_df: pd.DataFrame,
    date_column: str,
    metric_column: str | None,
) -> list[str]:
    candidates: list[str] = []
    for col in combined_df.columns:
        col_name = str(col)
        if col_name == date_column or col_name == metric_column:
            continue
        if ID_COLUMN_PATTERN.search(col_name):
            continue
        series = combined_df[col]
        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            continue
        if pd.api.types.is_datetime64_any_dtype(series):
            continue

        normalized = series.fillna(NULL_LABEL).astype(str)
        nunique = int(normalized.nunique())
        if 2 <= nunique <= 30:
            candidates.append(col_name)
    return candidates


def compute_contribution_analysis(
    df: pd.DataFrame,
    metric_name: str,
    aggregation: str,
    column: str | None,
    filters: list[dict[str, Any]] | None,
    date_column: str,
    current_start: str,
    current_end: str,
    previous_start: str,
    previous_end: str,
) -> dict[str, Any]:
    """Run deterministic period-over-period contribution analysis across candidate dimensions."""
    if aggregation not in ("sum", "count"):
        raise ValueError(
            f"Root-cause investigation supports sum and count metrics only; this metric uses {aggregation}."
        )
    if date_column not in df.columns:
        raise ValueError(f"Date column '{date_column}' does not exist in dataset.")
    if aggregation != "count" and (not column or column not in df.columns):
        raise ValueError(f"Metric column '{column}' does not exist in dataset.")

    parsed_dates = pd.to_datetime(df[date_column], errors="coerce", format="mixed")
    curr_start_dt = pd.to_datetime(current_start)
    curr_end_dt = pd.to_datetime(current_end)
    prev_start_dt = pd.to_datetime(previous_start)
    prev_end_dt = pd.to_datetime(previous_end)

    curr_raw = df[(parsed_dates >= curr_start_dt) & (parsed_dates <= curr_end_dt)].copy()
    prev_raw = df[(parsed_dates >= prev_start_dt) & (parsed_dates <= prev_end_dt)].copy()

    filter_specs = [FilterSpec.model_validate(f) for f in (filters or [])]
    dummy_spec = AnalysisSpec(
        supported=True,
        operation=aggregation,  # type: ignore[arg-type]
        column=column,
        filters=filter_specs,
    )

    curr_df = _apply_filters(curr_raw, dummy_spec)
    prev_df = _apply_filters(prev_raw, dummy_spec)

    curr_rows = int(len(curr_df))
    prev_rows = int(len(prev_df))
    row_delta = curr_rows - prev_rows
    row_direction = "grew" if row_delta > 0 else ("shrank" if row_delta < 0 else "unchanged")

    curr_val = _compute_period_metric(curr_df, aggregation, column)
    prev_val = _compute_period_metric(prev_df, aggregation, column)

    edge_case_notes: list[str] = []
    if curr_rows == 0 or prev_rows == 0:
        edge_case_notes.append(
            "One or both periods contain 0 matching rows after applying filters."
        )

    total_delta: float | None = None
    pct_change: float | None = None
    if curr_val is not None and prev_val is not None:
        total_delta = round(curr_val - prev_val, 6)
        if prev_val == 0:
            edge_case_notes.append(
                "Previous period metric value is 0; percentage change is undefined."
            )
        else:
            pct_change = round((total_delta / prev_val) * 100.0, 4)

    combined = pd.concat([curr_df, prev_df], ignore_index=True)
    candidate_dims = _select_candidate_dimensions(combined, date_column, column)

    dimensions_out: list[dict[str, Any]] = []
    overall_invariant_passed = total_delta is not None

    for dim in candidate_dims:
        curr_dim_series = curr_df[dim].fillna(NULL_LABEL).astype(str)
        prev_dim_series = prev_df[dim].fillna(NULL_LABEL).astype(str)
        all_vals = sorted(set(curr_dim_series.tolist()) | set(prev_dim_series.tolist()))

        breakdown: list[dict[str, Any]] = []
        for val in all_vals:
            c_sub = curr_df[curr_dim_series == val]
            p_sub = prev_df[prev_dim_series == val]

            c_v = _compute_period_metric(c_sub, aggregation, column)
            p_v = _compute_period_metric(p_sub, aggregation, column)
            c_num = float(c_v) if c_v is not None else 0.0
            p_num = float(p_v) if p_v is not None else 0.0
            delta = round(c_num - p_num, 6)

            share = (
                round(delta / total_delta, 6)
                if total_delta not in (None, 0)
                else None
            )
            if len(p_sub) == 0 and len(c_sub) > 0:
                presence = "current_only"
            elif len(c_sub) == 0 and len(p_sub) > 0:
                presence = "previous_only"
            else:
                presence = "both"

            breakdown.append(
                {
                    "value": val,
                    "current": round(c_num, 6),
                    "previous": round(p_num, 6),
                    "delta": delta,
                    "share_of_total_delta": share,
                    "presence": presence,
                }
            )

        breakdown.sort(key=lambda item: abs(item["delta"]), reverse=True)

        dim_delta_sum = sum(item["delta"] for item in breakdown)
        if total_delta is not None:
            tol = max(0.005 * abs(total_delta), 1e-6)
            dim_invariant_ok = abs(dim_delta_sum - total_delta) <= tol
        else:
            dim_invariant_ok = False

        if not dim_invariant_ok:
            overall_invariant_passed = False

        if total_delta not in (None, 0):
            aligned = [
                item
                for item in breakdown
                if (item["delta"] > 0) == (total_delta > 0)
            ]
            explained_abs = sum(abs(item["delta"]) for item in aligned[:3])
            explained_share = round(explained_abs / abs(total_delta), 6)
        else:
            explained_abs = sum(abs(item["delta"]) for item in breakdown[:3])
            explained_share = 0.0

        dimensions_out.append(
            {
                "dimension": dim,
                "invariant_passed": dim_invariant_ok,
                "delta_sum": round(dim_delta_sum, 6),
                "explained_top3_abs": round(explained_abs, 6),
                "explained_top3_share": explained_share,
                "values": breakdown,
            }
        )

    dimensions_out.sort(key=lambda d: d["explained_top3_abs"], reverse=True)

    return {
        "metric": {
            "name": metric_name,
            "aggregation": aggregation,
            "column": column,
            "filters": filters or [],
        },
        "periods": {
            "date_column": date_column,
            "current": {"start": current_start, "end": current_end},
            "previous": {"start": previous_start, "end": previous_end},
        },
        "headline": {
            "current_value": round(curr_val, 6) if curr_val is not None else None,
            "previous_value": round(prev_val, 6) if prev_val is not None else None,
            "total_delta": total_delta,
            "pct_change": pct_change,
            "current_row_count": curr_rows,
            "previous_row_count": prev_rows,
            "row_count_delta": row_delta,
            "filtered_row_set_direction": row_direction,
            "unfiltered_current_rows": int(len(curr_raw)),
            "unfiltered_previous_rows": int(len(prev_raw)),
        },
        "invariant_passed": overall_invariant_passed,
        "edge_case_notes": edge_case_notes,
        "dimensions_considered": [d["dimension"] for d in dimensions_out],
        "dimensions": dimensions_out,
    }
