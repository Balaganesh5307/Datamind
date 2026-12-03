"""Pydantic schemas and helpers for structured business metric definitions."""

from typing import Any, Literal

from fastapi import HTTPException, status
from pydantic import BaseModel, Field, model_validator


class MetricFilter(BaseModel):
    column: str = Field(..., min_length=1)
    op: Literal["eq", "neq", "in", "gt", "lt", "between"]
    value: Any

    @model_validator(mode="after")
    def validate_filter_value(self) -> "MetricFilter":
        if self.op == "in" and not isinstance(self.value, list):
            raise ValueError("Filter with op='in' requires a list value.")
        if self.op == "between" and (
            not isinstance(self.value, (list, tuple)) or len(self.value) != 2
        ):
            raise ValueError("Filter with op='between' requires a 2-element [low, high] list.")
        return self


class MetricDefinitionJson(BaseModel):
    aggregation: Literal["sum", "count", "count_distinct", "avg", "min", "max"]
    column: str | None = None
    filters: list[MetricFilter] = Field(default_factory=list)
    date_column: str | None = None

    @model_validator(mode="after")
    def validate_column_for_agg(self) -> "MetricDefinitionJson":
        if self.aggregation != "count" and not (self.column and self.column.strip()):
            raise ValueError(
                f"Aggregation '{self.aggregation}' requires a target column."
            )
        return self


def validate_metric_columns_against_schema(
    definition: MetricDefinitionJson,
    schema_json: list[dict[str, Any]],
) -> None:
    """Reject metric definitions referencing columns not present in dataset schema."""
    valid_cols = {str(c.get("name")) for c in schema_json if c.get("name")}

    if definition.column and definition.column != "*" and definition.column not in valid_cols:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Metric column '{definition.column}' does not exist in dataset schema.",
        )

    if definition.date_column and definition.date_column not in valid_cols:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Date column '{definition.date_column}' does not exist in dataset schema.",
        )

    for flt in definition.filters:
        if flt.column not in valid_cols:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Filter column '{flt.column}' does not exist in dataset schema.",
            )


def render_metric_plain_text(name: str, description: str, def_json: dict[str, Any]) -> str:
    """Render a structured metric definition as concise plain text for LLM prompts."""
    agg = def_json.get("aggregation", "count")
    col = def_json.get("column") or "*"
    filters = def_json.get("filters") or []
    date_col = def_json.get("date_column")

    op_map = {
        "eq": "=",
        "neq": "!=",
        "in": "IN",
        "gt": ">",
        "lt": "<",
        "between": "BETWEEN",
    }

    parts = [f"{agg} of {col}"]
    if filters:
        f_strs = []
        for f in filters:
            op_sym = op_map.get(f.get("op", "eq"), f.get("op", "="))
            val = f.get("value")
            if f.get("op") == "between" and isinstance(val, list) and len(val) == 2:
                f_strs.append(f"{f['column']} BETWEEN {val[0]!r} AND {val[1]!r}")
            else:
                f_strs.append(f"{f['column']} {op_sym} {val!r}")
        parts.append("where " + " AND ".join(f_strs))

    if date_col:
        parts.append(f"(default date column: {date_col})")

    desc_part = f" — {description.strip()}" if description and description.strip() else ""
    return f"{name}: {' '.join(parts)}{desc_part}"
