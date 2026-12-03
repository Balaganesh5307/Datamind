"""Check B: Percentage change recalculation from executed result values."""

import math
import re
from typing import Any

PCT_CHANGE_RE = re.compile(
    r"(?P<verb>increas\w*|decreas\w*|grew|growth|dropp\w*|declin\w*|ris\w*|rose|fell|fall|up|down|chang\w*|gain\w*|loss\w*)"
    r"[^.%0-9-]{0,25}"
    r"(?P<sign>[+-])?\s*(?P<pct>\d+(?:\.\d+)?)\s*%",
    re.IGNORECASE,
)

PCT_CHANGE_PREFIX_RE = re.compile(
    r"(?P<sign>[+-])?\s*(?P<pct>\d+(?:\.\d+)?)\s*%\s*"
    r"(?P<verb>increase|decrease|growth|drop|decline|rise|fall|change|gain|loss|higher|lower)",
    re.IGNORECASE,
)

NEGATIVE_VERBS = ("decreas", "dropp", "drop", "declin", "fell", "fall", "down", "loss", "lower")


def _extract_claimed_pct_change(answer_text: str) -> float | None:
    for pat in (PCT_CHANGE_RE, PCT_CHANGE_PREFIX_RE):
        m = pat.search(answer_text or "")
        if m:
            pct = float(m.group("pct"))
            sign = m.group("sign")
            verb = (m.group("verb") or "").lower()
            if sign == "-":
                return -pct
            if sign == "+":
                return pct
            if any(verb.startswith(neg) for neg in NEGATIVE_VERBS):
                return -pct
            return pct
    return None


def _find_two_source_values(rows: list[dict[str, Any]]) -> tuple[float, float] | None:
    """Identify (old_value, new_value) from a 2-row or 2-column result, or return None."""
    if not rows:
        return None

    def _to_float(v: Any) -> float | None:
        if isinstance(v, bool) or v is None:
            return None
        if isinstance(v, (int, float)):
            f = float(v)
            return None if (math.isnan(f) or math.isinf(f)) else f
        return None

    # Case 1: Single row with named old/new numeric columns (or 2 numeric columns)
    if len(rows) == 1:
        row = rows[0]
        old_val = None
        new_val = None
        for k, v in row.items():
            kl = k.lower()
            fv = _to_float(v)
            if fv is None:
                continue
            if any(tok in kl for tok in ("old", "prev", "previous", "prior", "start", "before", "p1")):
                old_val = fv
            elif any(tok in kl for tok in ("new", "curr", "current", "end", "after", "p2")):
                new_val = fv
        if old_val is not None and new_val is not None:
            return old_val, new_val

    # Case 2: Exactly 2 rows with a single numeric metric column
    if len(rows) == 2:
        numeric_cols = [
            k for k in rows[0].keys()
            if _to_float(rows[0].get(k)) is not None and _to_float(rows[1].get(k)) is not None
        ]
        # Prefer a non-period/non-year column if multiple numeric columns exist
        metric_cols = [
            c for c in numeric_cols
            if not any(tok in c.lower() for tok in ("year", "month", "quarter", "period", "id"))
        ]
        target_col = metric_cols[0] if len(metric_cols) == 1 else (numeric_cols[0] if len(numeric_cols) == 1 else None)
        if target_col:
            v0 = _to_float(rows[0][target_col])
            v1 = _to_float(rows[1][target_col])
            if v0 is not None and v1 is not None:
                return v0, v1

    return None


def check_percentage_change(
    answer_text: str,
    result_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Recompute percentage change from two source values in result_rows if claimed."""
    claimed = _extract_claimed_pct_change(answer_text)
    if claimed is None:
        return {
            "status": "not_applicable",
            "claimed_pct": None,
            "computed_pct": None,
            "source_values": None,
            "details": "No percentage change claim detected in answer.",
        }

    pair = _find_two_source_values(result_rows)
    if pair is None:
        return {
            "status": "not_checkable",
            "claimed_pct": claimed,
            "computed_pct": None,
            "source_values": None,
            "details": "Answer states a percentage change, but two source values could not be unambiguously identified in the result.",
        }

    old_val, new_val = pair
    if old_val == 0:
        return {
            "status": "not_checkable",
            "claimed_pct": claimed,
            "computed_pct": None,
            "source_values": {"old": old_val, "new": new_val},
            "details": "Base (old) value is 0, so percentage change is undefined.",
        }

    computed = ((new_val - old_val) / old_val) * 100.0
    tol = max(0.005 * abs(computed), 0.1)
    passed = abs(claimed - computed) <= tol

    return {
        "status": "pass" if passed else "fail",
        "claimed_pct": round(claimed, 4),
        "computed_pct": round(computed, 4),
        "source_values": {"old": old_val, "new": new_val},
        "details": (
            f"Claimed {claimed:.2f}% matches recomputed {computed:.2f}% from ({new_val} - {old_val}) / {old_val} * 100."
            if passed
            else f"Claimed {claimed:.2f}% does not match recomputed {computed:.2f}% from ({new_val} - {old_val}) / {old_val} * 100."
        ),
    }
