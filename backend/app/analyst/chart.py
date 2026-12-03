import re
from datetime import date, datetime
from typing import Any

ISO_DATE_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$"
)


def _is_numeric_col(values: list[Any]) -> bool:
    non_null = [v for v in values if v is not None]
    if not non_null:
        return False
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in non_null)


def _is_date_col(values: list[Any]) -> bool:
    non_null = [v for v in values if v is not None]
    if not non_null:
        return False
    for v in non_null:
        if isinstance(v, (date, datetime)):
            continue
        if isinstance(v, str) and ISO_DATE_RE.match(v.strip()):
            continue
        return False
    return True


def suggest_chart(columns: list[str], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministically suggest a chart type (bar, line, or none) from the result shape."""
    if len(columns) != 2 or len(rows) == 0:
        return {"type": "none"}

    c1, c2 = columns[0], columns[1]
    vals1 = [r.get(c1) for r in rows]
    vals2 = [r.get(c2) for r in rows]

    c1_num = _is_numeric_col(vals1)
    c2_num = _is_numeric_col(vals2)

    if c1_num == c2_num:
        # Either both numeric or neither numeric -> no chart
        return {"type": "none"}

    x_key, x_vals, y_key = (c2, vals2, c1) if c1_num else (c1, vals1, c2)

    if _is_date_col(x_vals):
        return {"type": "line", "x_key": x_key, "y_key": y_key}

    return {"type": "bar", "x_key": x_key, "y_key": y_key}
