"""Deterministic evidence builder from validated SQL via sqlglot (no LLM)."""

import re
from typing import Any

import sqlglot
from sqlglot import exp

DATE_LITERAL_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def build_evidence(
    run_id: str,
    dataset_name: str,
    version_no: int,
    validated_sql: str,
    result_columns: list[str],
    row_count: int,
    truncated: bool,
    metric_used: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Parse validated_sql with sqlglot and build deterministic evidence_json."""
    columns_used: list[str] = []
    tables: list[str] = []
    aggregates: list[str] = []
    filters: list[str] = []
    group_by: list[str] = []
    date_ranges: list[str] = []

    try:
        stmt = sqlglot.parse_one(validated_sql, read="duckdb")
    except Exception:
        stmt = None

    if stmt is not None:
        cte_names = {
            cte.alias_or_name.lower()
            for cte in stmt.find_all(exp.CTE)
            if cte.alias_or_name
        }

        seen_cols: set[str] = set()
        for col in stmt.find_all(exp.Column):
            name = col.name
            if name and name not in seen_cols:
                seen_cols.add(name)
                columns_used.append(name)

        seen_tables: set[str] = set()
        for tbl in stmt.find_all(exp.Table):
            tname = tbl.name
            if tname and tname.lower() not in cte_names and tname not in seen_tables:
                seen_tables.add(tname)
                tables.append(tname)

        seen_aggs: set[str] = set()
        for agg in stmt.find_all(exp.AggFunc):
            agg_sql = agg.sql(dialect="duckdb")
            if agg_sql not in seen_aggs:
                seen_aggs.add(agg_sql)
                aggregates.append(agg_sql)

        for where in stmt.find_all(exp.Where):
            where_sql = where.this.sql(dialect="duckdb")
            filters.append(where_sql)
            if DATE_LITERAL_RE.search(where_sql):
                date_ranges.append(where_sql)

        for grp in stmt.find_all(exp.Group):
            for expr in grp.expressions:
                group_by.append(expr.sql(dialect="duckdb"))

    # Deterministic plain-text formula description
    parts: list[str] = []
    if aggregates:
        parts.append(f"Computed {', '.join(aggregates)}")
    elif columns_used:
        parts.append(f"Selected {', '.join(columns_used)}")
    else:
        parts.append("Executed query")

    if group_by:
        parts.append(f"grouped by {', '.join(group_by)}")
    if filters:
        parts.append(f"filtered by ({' AND '.join(filters)})")

    formula_description = " ".join(parts) + "."

    return {
        "execution_id": run_id,
        "dataset_name": dataset_name,
        "dataset_version": version_no,
        "tables": tables,
        "columns_used": columns_used,
        "aggregate_operations": aggregates,
        "filters": filters,
        "group_by": group_by,
        "date_range": date_ranges if date_ranges else None,
        "formula_description": formula_description,
        "metric_used": metric_used,
        "result_summary": {
            "columns": result_columns,
            "row_count": row_count,
            "truncated": truncated,
        },
    }
