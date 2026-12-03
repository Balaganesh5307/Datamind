"""Deterministic correctness judge for executed SQL results and answer text."""

import math
from typing import Any

from app.verification.numbers import check_numbers_in_answer
from app.verification.recompute import compare_results


def _to_float(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(val, str):
        try:
            f = float(val.replace(",", "").strip())
            return None if (math.isnan(f) or math.isinf(f)) else f
        except ValueError:
            return None
    return None


def _scalar_matches(expected: Any, actual: Any) -> bool:
    exp_f = _to_float(expected)
    act_f = _to_float(actual)
    if exp_f is not None and act_f is not None:
        tol = max(0.005 * max(abs(exp_f), 1e-12), 1e-6)
        return abs(act_f - exp_f) <= tol
    return str(expected).strip().lower() == str(actual).strip().lower()


def judge_result(
    question_item: dict[str, Any],
    result_json: dict[str, Any] | None,
) -> tuple[bool, str]:
    """Deterministically judge whether executed result rows match ground truth."""
    if not result_json or result_json.get("rows") is None:
        return False, "No executed result rows."

    actual_rows: list[dict[str, Any]] = result_json["rows"]
    exp_type = question_item["expected_type"]

    if exp_type == "scalar":
        exp_val = question_item["expected_value"]
        if len(actual_rows) != 1:
            return False, f"Expected 1 scalar row, got {len(actual_rows)}."
        vals = list(actual_rows[0].values())
        if len(vals) == 1:
            ok = _scalar_matches(exp_val, vals[0])
            return ok, ("Matched scalar value." if ok else f"Scalar mismatch: expected {exp_val}, got {vals[0]}.")
        # If multiple columns returned (e.g. period-over-period), check if any value matches expected
        if any(_scalar_matches(exp_val, v) for v in vals):
            return True, "Matched scalar value in single-row output."
        return False, f"Scalar {exp_val} not found in row {actual_rows[0]}."

    # exp_type == "rows"
    exp_rows = question_item["expected_rows"] or []
    ordered = question_item.get("category") == "top_n"
    ok, detail = compare_results(exp_rows, actual_rows, ordered=ordered)
    return ok, detail


def judge_answer_text(
    question_item: dict[str, Any],
    answer_text: str | None,
) -> tuple[bool, dict[str, Any]]:
    """Check whether all claimed numbers in answer_text appear in the expected ground truth."""
    if not answer_text or not answer_text.strip():
        return False, {"status": "fail", "details": "Answer text is empty."}

    if question_item["expected_type"] == "scalar":
        expected_rows = [{"expected": question_item["expected_value"]}]
    else:
        expected_rows = question_item["expected_rows"] or []

    res = check_numbers_in_answer(answer_text, expected_rows)
    return res["status"] == "pass", res
