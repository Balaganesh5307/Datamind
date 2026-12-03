import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from app.llm.client import LLMClient, LLMError
from app.metrics import render_metric_plain_text


class FilterSpec(BaseModel):
    column: str
    op: Literal["eq", "neq", "in", "between", "gt", "lt"]
    value: Any


class DateRangeSpec(BaseModel):
    column: str
    start: str
    end: str


class PeriodOverPeriodSpec(BaseModel):
    date_column: str
    period_1_start: str
    period_1_end: str
    period_2_start: str
    period_2_end: str
    metric_operation: Literal["sum", "count", "count_distinct", "avg", "min", "max"] = "sum"


class AnalysisSpec(BaseModel):
    supported: bool
    metric_name: str | None = None
    operation: Literal[
        "sum",
        "count",
        "count_distinct",
        "avg",
        "min",
        "max",
        "period_over_period_change",
    ] | None = None
    column: str | None = None
    group_by: str | None = None
    filters: list[FilterSpec] = Field(default_factory=list)
    date_range: DateRangeSpec | None = None
    top_n: int | None = Field(default=None, ge=1, le=10000)
    order: Literal["asc", "desc"] = "desc"
    period_over_period: PeriodOverPeriodSpec | None = None
    reason: str | None = None


def _strip_json_fences(raw_text: str) -> str:
    text = (raw_text or "").strip()
    m = re.match(r"^```(?:json)?\s*\n?(.*?)\n?```$", text, flags=re.IGNORECASE | re.DOTALL)
    return m.group(1).strip() if m else text


def extract_analysis_spec(
    llm_client: LLMClient,
    schema_json: list[dict[str, Any]],
    sample_rows: list[dict[str, Any]],
    question: str,
    metric_definitions: list[dict[str, Any]] | None = None,
) -> AnalysisSpec:
    """Ask the LLM to translate the question into a strict JSON AnalysisSpec without seeing SQL."""
    schema_lines = "\n".join(
        f'- "{col.get("name")}" ({col.get("dtype")})' for col in schema_json
    )
    limited_samples = (sample_rows or [])[:5]

    metrics_block = ""
    if metric_definitions:
        rendered = "\n".join(
            f"- {render_metric_plain_text(m['name'], m.get('description', ''), m['definition_json'])}"
            for m in metric_definitions
        )
        metrics_block = (
            "\nDefined business metrics:\n"
            f"{rendered}\n"
            'If the question asks about one of these defined metrics, set "metric_name" to its exact name '
            '(and set "operation" to its aggregation, "column" to its column; do NOT restate its filters—the backend applies them).\n'
        )

    system_prompt = (
        "You convert a natural-language analytics question into a strict JSON query specification.\n"
        "Columns:\n"
        f"{schema_lines}\n"
        f"{metrics_block}\n"
        "First 5 sample rows:\n"
        f"{json.dumps(limited_samples, default=str)}\n\n"
        "Supported operations ONLY:\n"
        '- "sum", "count", "count_distinct", "avg", "min", "max"\n'
        '- "period_over_period_change" (requires period_over_period with two explicit date ranges)\n'
        "Optional fields:\n"
        '- "metric_name": exact defined metric name if applicable, else null\n'
        '- "column": exact column name (or "*" for count)\n'
        '- "group_by": single exact column name or null\n'
        '- "filters": list of {"column": str, "op": "eq"|"neq"|"in"|"between"|"gt"|"lt", "value": any}\n'
        '  (for "between", value must be [low, high]; for "in", value must be a list)\n'
        '- "date_range": {"column": str, "start": "YYYY-MM-DD", "end": "YYYY-MM-DD"} or null\n'
        '- "top_n": integer or null, "order": "asc"|"desc"\n\n'
        "Rules:\n"
        "1. Return ONLY valid JSON (no markdown, no prose).\n"
        "2. If the question requires ratios, multi-column group-by, window functions, correlation, "
        "custom arithmetic, or anything outside the supported operations above, return:\n"
        '   {"supported": false, "reason": "brief reason"}\n'
        "3. Otherwise return {\"supported\": true, ...}."
    )

    try:
        raw = llm_client.generate(
            system_prompt,
            [{"role": "user", "content": question.strip()}],
        )
    except LLMError as exc:
        return AnalysisSpec(supported=False, reason=f"Spec extraction failed: {exc}")

    cleaned = _strip_json_fences(raw)
    try:
        return AnalysisSpec.model_validate_json(cleaned)
    except (ValidationError, ValueError) as exc:
        return AnalysisSpec(supported=False, reason=f"Invalid spec JSON: {exc}")
