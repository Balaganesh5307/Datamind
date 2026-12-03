"""Check C: Deterministic Pandas recomputation from AnalysisSpec (no eval/exec)."""

import math
from datetime import date, datetime
from typing import Any

import pandas as pd

from app.verification.spec import AnalysisSpec, FilterSpec


class RecomputationError(ValueError):
    """Raised when a spec cannot be safely executed on the DataFrame."""


def resolve_spec_with_metrics(
    spec: AnalysisSpec,
    metric_definitions: list[dict[str, Any]] | None = None,
) -> tuple[AnalysisSpec, dict[str, Any] | None]:
    """Deterministically apply a stored metric definition onto the AnalysisSpec."""
    if not spec.supported or not spec.metric_name or not metric_definitions:
        return spec, None

    target = spec.metric_name.strip().lower()
    matched = next(
        (m for m in metric_definitions if str(m.get("name", "")).strip().lower() == target),
        None,
    )
    if matched is None:
        return spec, None

    def_json = matched.get("definition_json") or {}
    metric_filters = [FilterSpec.model_validate(f) for f in (def_json.get("filters") or [])]

    # Deduplicate filters if LLM restated any identical filter
    existing_keys = {(f.column, f.op, str(f.value)) for f in metric_filters}
    extra_filters = [
        f for f in spec.filters if (f.column, f.op, str(f.value)) not in existing_keys
    ]

    updated = spec.model_copy(deep=True)
    updated.column = def_json.get("column")
    updated.filters = metric_filters + extra_filters

    if updated.operation == "period_over_period_change" and updated.period_over_period:
        updated.period_over_period.metric_operation = def_json.get("aggregation", "sum")
    else:
        updated.operation = def_json.get("aggregation", updated.operation)

    metric_evidence = {
        "name": matched.get("name"),
        "definition": def_json,
    }
    return updated, metric_evidence


def _apply_filters(df: pd.DataFrame, spec: AnalysisSpec) -> pd.DataFrame:
    out = df
    for flt in spec.filters:
        if flt.column not in out.columns:
            raise RecomputationError(f"Unknown filter column '{flt.column}'.")
        series = out[flt.column]

        if flt.op == "eq":
            if pd.api.types.is_numeric_dtype(series) and not isinstance(flt.value, bool):
                num_val = pd.to_numeric(flt.value, errors="coerce")
                if pd.notna(num_val):
                    out = out[pd.to_numeric(series, errors="coerce") == num_val]
                    continue
            out = out[series.notna() & (series.astype(str).str.strip() == str(flt.value).strip())]

        elif flt.op == "neq":
            if pd.api.types.is_numeric_dtype(series) and not isinstance(flt.value, bool):
                num_val = pd.to_numeric(flt.value, errors="coerce")
                if pd.notna(num_val):
                    s_num = pd.to_numeric(series, errors="coerce")
                    out = out[s_num.notna() & (s_num != num_val)]
                    continue
            out = out[series.notna() & (series.astype(str).str.strip() != str(flt.value).strip())]

        elif flt.op == "in":
            if not isinstance(flt.value, list):
                raise RecomputationError("'in' filter requires a list value.")
            if pd.api.types.is_numeric_dtype(series):
                nums = [pd.to_numeric(v, errors="coerce") for v in flt.value]
                out = out[pd.to_numeric(series, errors="coerce").isin(nums)]
            else:
                targets = {str(v).strip() for v in flt.value}
                out = out[series.astype(str).str.strip().isin(targets)]

        elif flt.op == "between":
            if not isinstance(flt.value, (list, tuple)) or len(flt.value) != 2:
                raise RecomputationError("'between' filter requires a 2-element [low, high] list.")
            low, high = flt.value[0], flt.value[1]
            if pd.api.types.is_numeric_dtype(series):
                s_num = pd.to_numeric(series, errors="coerce")
                out = out[(s_num >= float(low)) & (s_num <= float(high))]
            else:
                s_dt = pd.to_datetime(series, errors="coerce", format="mixed")
                out = out[(s_dt >= pd.to_datetime(low)) & (s_dt <= pd.to_datetime(high))]

        elif flt.op in ("gt", "lt"):
            if pd.api.types.is_numeric_dtype(series):
                s_num = pd.to_numeric(series, errors="coerce")
                bound = float(flt.value)
                out = out[s_num > bound] if flt.op == "gt" else out[s_num < bound]
            else:
                s_dt = pd.to_datetime(series, errors="coerce", format="mixed")
                bound_dt = pd.to_datetime(flt.value)
                out = out[s_dt > bound_dt] if flt.op == "gt" else out[s_dt < bound_dt]

    if spec.date_range is not None:
        dr = spec.date_range
        if dr.column not in out.columns:
            raise RecomputationError(f"Unknown date_range column '{dr.column}'.")
        s_dt = pd.to_datetime(out[dr.column], errors="coerce", format="mixed")
        start_dt = pd.to_datetime(dr.start)
        end_dt = pd.to_datetime(dr.end)
        out = out[(s_dt >= start_dt) & (s_dt <= end_dt)]

    return out


def _aggregate_series(series: pd.Series, op: str) -> Any:
    if op == "count":
        return int(series.notna().sum())
    if op == "count_distinct":
        return int(series.dropna().nunique())

    num = pd.to_numeric(series, errors="coerce").dropna()
    if len(num) == 0:
        return None
    if op == "sum":
        return float(num.sum())
    if op == "avg":
        return float(num.mean())
    if op == "min":
        return float(num.min())
    if op == "max":
        return float(num.max())
    raise RecomputationError(f"Unsupported aggregate operation '{op}'.")


def execute_spec_with_pandas(df: pd.DataFrame, spec: AnalysisSpec) -> list[dict[str, Any]]:
    """Deterministically execute an AnalysisSpec on a DataFrame using Pandas."""
    if not spec.supported or not spec.operation:
        raise RecomputationError("Spec is not supported.")

    filtered = _apply_filters(df.copy(), spec)

    if spec.operation == "period_over_period_change":
        pop = spec.period_over_period
        if pop is None:
            raise RecomputationError("period_over_period details are required.")
        if pop.date_column not in filtered.columns:
            raise RecomputationError(f"Unknown date column '{pop.date_column}'.")
        if pop.metric_operation != "count" and (not spec.column or spec.column not in filtered.columns):
            raise RecomputationError(f"Unknown metric column '{spec.column}'.")

        s_dt = pd.to_datetime(filtered[pop.date_column], errors="coerce", format="mixed")
        p1 = filtered[(s_dt >= pd.to_datetime(pop.period_1_start)) & (s_dt <= pd.to_datetime(pop.period_1_end))]
        p2 = filtered[(s_dt >= pd.to_datetime(pop.period_2_start)) & (s_dt <= pd.to_datetime(pop.period_2_end))]

        if pop.metric_operation == "count" and (not spec.column or spec.column == "*"):
            v1 = int(len(p1))
            v2 = int(len(p2))
        else:
            v1 = _aggregate_series(p1[spec.column], pop.metric_operation)
            v2 = _aggregate_series(p2[spec.column], pop.metric_operation)

        pct = ((float(v2) - float(v1)) / float(v1) * 100.0) if (v1 is not None and v2 is not None and float(v1) != 0) else None
        return [
            {"period": "period_1", "value": v1},
            {"period": "period_2", "value": v2, "pct_change": pct},
        ]

    # Scalar or grouped aggregate
    col = spec.column
    if spec.operation == "count" and (not col or col == "*"):
        if spec.group_by:
            if spec.group_by not in filtered.columns:
                raise RecomputationError(f"Unknown group_by column '{spec.group_by}'.")
            grouped = (
                filtered.groupby(spec.group_by, dropna=False)
                .size()
                .reset_index(name="value")
            )
        else:
            return [{"value": int(len(filtered))}]
    else:
        if not col or col not in filtered.columns:
            raise RecomputationError(f"Unknown target column '{col}'.")
        if spec.group_by:
            if spec.group_by not in filtered.columns:
                raise RecomputationError(f"Unknown group_by column '{spec.group_by}'.")
            rows_out: list[dict[str, Any]] = []
            for key, grp in filtered.groupby(spec.group_by, dropna=False):
                val = _aggregate_series(grp[col], spec.operation)
                rows_out.append({spec.group_by: None if pd.isna(key) else key, "value": val})
            grouped = pd.DataFrame(rows_out)
        else:
            return [{"value": _aggregate_series(filtered[col], spec.operation)}]

    if spec.top_n is not None:
        grouped = grouped.sort_values(
            by="value",
            ascending=(spec.order == "asc"),
            na_position="last",
        ).head(spec.top_n)

    records = grouped.to_dict(orient="records")
    return [
        {k: (None if pd.isna(v) else v) for k, v in row.items()}
        for row in records
    ]


def _norm_cell(val: Any) -> tuple[str, Any]:
    if val is None:
        return ("null", None)
    if isinstance(val, bool):
        return ("bool", val)
    if isinstance(val, (int, float)):
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return ("null", None)
        return ("num", f)
    if isinstance(val, (datetime, date, pd.Timestamp)):
        return ("str", val.isoformat()[:10])
    s = str(val).strip()
    # Try numeric parse if string looks like a number
    try:
        return ("num", float(s))
    except ValueError:
        pass
    # Normalize ISO timestamp prefix to YYYY-MM-DD if it has midnight time
    if len(s) >= 10 and s[4:5] == "-" and s[7:8] == "-" and s[10:] in ("T00:00:00", " 00:00:00"):
        s = s[:10]
    return ("str", s)


def _cells_match(c1: tuple[str, Any], c2: tuple[str, Any]) -> bool:
    if c1[0] != c2[0]:
        return False
    if c1[0] == "num":
        a, b = float(c1[1]), float(c2[1])
        tol = max(0.005 * max(abs(a), abs(b)), 1e-6)
        return abs(a - b) <= tol
    return c1[1] == c2[1]


def _rows_match(r1: list[tuple[str, Any]], r2: list[tuple[str, Any]]) -> bool:
    if len(r1) != len(r2):
        return False
    # Match values regardless of column order/aliasing within a row
    used = [False] * len(r2)
    for item1 in r1:
        found = False
        for idx, item2 in enumerate(r2):
            if not used[idx] and _cells_match(item1, item2):
                used[idx] = True
                found = True
                break
        if not found:
            return False
    return True


def compare_results(
    pandas_rows: list[dict[str, Any]],
    duckdb_rows: list[dict[str, Any]],
    ordered: bool = False,
) -> tuple[bool, str]:
    """Normalize and compare Pandas recomputed rows against DuckDB executed rows."""
    if len(pandas_rows) != len(duckdb_rows):
        return False, f"Row count mismatch: Pandas computed {len(pandas_rows)} row(s), DuckDB returned {len(duckdb_rows)}."

    if len(pandas_rows) == 0:
        return True, "Both Pandas and DuckDB returned 0 rows."

    p_norm = [[_norm_cell(v) for v in row.values()] for row in pandas_rows]
    d_norm = [[_norm_cell(v) for v in row.values()] for row in duckdb_rows]

    if ordered:
        for i, (pr, dr) in enumerate(zip(p_norm, d_norm)):
            if not _rows_match(pr, dr):
                return False, f"Ordered row mismatch at index {i}."
        return True, f"All {len(p_norm)} ordered row(s) matched Pandas recomputation."

    # Order-insensitive multiset match
    used = [False] * len(d_norm)
    for pr in p_norm:
        found = False
        for idx, dr in enumerate(d_norm):
            if not used[idx] and _rows_match(pr, dr):
                used[idx] = True
                found = True
                break
        if not found:
            return False, "Result row values did not match Pandas recomputation."

    return True, f"All {len(p_norm)} row(s) matched Pandas recomputation."


def run_independent_recomputation(
    df: pd.DataFrame,
    spec: AnalysisSpec,
    duckdb_rows: list[dict[str, Any]],
    metric_definitions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute spec in Pandas (applying stored metric definitions) and compare with DuckDB result."""
    if not spec.supported:
        return {
            "status": "unsupported",
            "spec": spec.model_dump(),
            "details": spec.reason or "Question type is not supported by deterministic recomputation.",
        }

    resolved_spec, metric_used = resolve_spec_with_metrics(spec, metric_definitions)

    try:
        pandas_rows = execute_spec_with_pandas(df, resolved_spec)
    except RecomputationError as exc:
        return {
            "status": "unsupported",
            "spec": resolved_spec.model_dump(),
            "metric_used": metric_used,
            "details": f"Could not execute spec safely: {exc}",
        }

    matched, details = compare_results(
        pandas_rows,
        duckdb_rows,
        ordered=bool(resolved_spec.top_n),
    )

    return {
        "status": "pass" if matched else "fail",
        "spec": resolved_spec.model_dump(),
        "metric_used": metric_used,
        "pandas_row_count": len(pandas_rows),
        "duckdb_row_count": len(duckdb_rows),
        "details": details,
    }
