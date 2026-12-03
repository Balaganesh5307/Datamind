"""Deterministic correctness judge for executed SQL results and answer text.

Numeric matching uses exact equality after rounding both values to 2 decimal
places, or relative tolerance 1e-6 for very large numbers.
"""

import math
from datetime import date, datetime
from typing import Any

from app.verification.numbers import check_numbers_in_answer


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


def _numbers_match_exact(expected: float, actual: float) -> bool:
    if round(actual, 2) == round(expected, 2):
        return True
    return abs(actual - expected) <= 1e-6 * max(abs(expected), 1.0)


def _scalar_matches(expected: Any, actual: Any) -> bool:
    exp_f = _to_float(expected)
    act_f = _to_float(actual)
    if exp_f is not None and act_f is not None:
        return _numbers_match_exact(exp_f, act_f)
    return str(expected).strip().lower() == str(actual).strip().lower()


def _norm_cell(val: Any) -> tuple[str, Any]:
    if val is None:
        return ("null", None)
    if isinstance(val, bool):
        return ("bool", val)
    f = _to_float(val)
    if f is not None:
        return ("num", f)
    if isinstance(val, (datetime, date)):
        return ("str", val.isoformat()[:10])
    s = str(val).strip()
    if len(s) >= 10 and s[4:5] == "-" and s[7:8] == "-" and s[10:] in ("T00:00:00", " 00:00:00"):
        s = s[:10]
    return ("str", s)


def _cells_match_exact(c1: tuple[str, Any], c2: tuple[str, Any]) -> bool:
    if c1[0] != c2[0]:
        return False
    if c1[0] == "num":
        return _numbers_match_exact(float(c1[1]), float(c2[1]))
    return c1[1] == c2[1]


def _rows_match_exact(r1: list[tuple[str, Any]], r2: list[tuple[str, Any]]) -> bool:
    if len(r1) != len(r2):
        return False
    used = [False] * len(r2)
    for item1 in r1:
        found = False
        for idx, item2 in enumerate(r2):
            if not used[idx] and _cells_match_exact(item1, item2):
                used[idx] = True
                found = True
                break
        if not found:
            return False
    return True


def _compare_rows_exact(
    expected_rows: list[dict[str, Any]],
    actual_rows: list[dict[str, Any]],
    ordered: bool,
) -> tuple[bool, str]:
    if len(expected_rows) != len(actual_rows):
        return False, f"Row count mismatch: expected {len(expected_rows)}, got {len(actual_rows)}."
    if len(expected_rows) == 0:
        return True, "Both expected and actual have 0 rows."

    e_norm = [[_norm_cell(v) for v in row.values()] for row in expected_rows]
    a_norm = [[_norm_cell(v) for v in row.values()] for row in actual_rows]

    if ordered:
        for i, (er, ar) in enumerate(zip(e_norm, a_norm)):
            if not _rows_match_exact(er, ar):
                return False, f"Ordered row mismatch at index {i}."
        return True, f"All {len(e_norm)} ordered row(s) matched."

    used = [False] * len(a_norm)
    for er in e_norm:
        found = False
        for idx, ar in enumerate(a_norm):
            if not used[idx] and _rows_match_exact(er, ar):
                used[idx] = True
                found = True
                break
        if not found:
            return False, "Result row values did not match expected rows."
    return True, f"All {len(e_norm)} row(s) matched."


def judge_result(
    question_item: dict[str, Any],
    result_json: dict[str, Any] | None,
) -> tuple[bool, str, bool]:
    """Deterministically judge result rows. Returns (result_correct, reason, ambiguous)."""
    if not result_json or result_json.get("rows") is None:
        return False, "No executed result rows.", False

    actual_rows: list[dict[str, Any]] = result_json["rows"]
    exp_type = question_item["expected_type"]

    if exp_type == "scalar":
        exp_val = question_item["expected_value"]
        if len(actual_rows) != 1:
            return False, f"Expected 1 scalar row, got {len(actual_rows)}.", False

        row = actual_rows[0]
        if len(row) == 1:
            actual_val = next(iter(row.values()))
            ok = _scalar_matches(exp_val, actual_val)
            return (
                ok,
                "Matched scalar value." if ok else f"Scalar mismatch: expected {exp_val}, got {actual_val}.",
                False,
            )

        # Single-row multi-column result: require expected_column
        exp_col = question_item.get("expected_column")
        if not exp_col:
            return (
                False,
                "Ambiguous: single-row result has multiple columns and no expected_column is specified.",
                True,
            )

        matched_key = next(
            (k for k in row.keys() if k.lower() == str(exp_col).strip().lower()),
            None,
        )
        if matched_key is None:
            return False, f"Expected column '{exp_col}' not found in result columns {list(row.keys())}.", False

        actual_val = row[matched_key]
        ok = _scalar_matches(exp_val, actual_val)
        return (
            ok,
            (
                f"Matched column '{matched_key}'."
                if ok
                else f"Column '{matched_key}' mismatch: expected {exp_val}, got {actual_val}."
            ),
            False,
        )

    # exp_type == "rows"
    exp_rows = question_item["expected_rows"] or []
    ordered = question_item.get("category") == "top_n"
    ok, detail = _compare_rows_exact(exp_rows, actual_rows, ordered=ordered)
    return ok, detail, False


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
