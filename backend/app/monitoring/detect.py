"""Deterministic robust-Z + percentage-change anomaly detector."""

import statistics
from typing import Any


def detect_anomaly(
    complete_buckets: list[dict[str, Any]],
    window_periods: int = 8,
    z_threshold: float = 3.5,
    min_pct_change: float = 10.0,
    partial_skipped: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate the latest complete bucket against the trailing window_periods complete buckets."""
    if len(complete_buckets) < window_periods + 1:
        hist_count = max(0, len(complete_buckets) - 1)
        return {
            "status": "insufficient_history",
            "alert": False,
            "latest_period": complete_buckets[-1] if complete_buckets else None,
            "previous_period": complete_buckets[-2] if len(complete_buckets) >= 2 else None,
            "observed": complete_buckets[-1]["value"] if complete_buckets else None,
            "expected": None,
            "mad": None,
            "robust_z": None,
            "pct_change": None,
            "direction": None,
            "mad_zero_fallback": False,
            "expected_is_zero": False,
            "series_used": complete_buckets,
            "partial_skipped": partial_skipped,
            "rules_applied": [
                f"Insufficient history: need {window_periods} complete historical periods before the latest complete period (found {hist_count})."
            ],
        }

    latest = complete_buckets[-1]
    previous = complete_buckets[-2]
    trailing = complete_buckets[-(window_periods + 1) : -1]
    series_used = trailing + [latest]

    trailing_vals = [float(b["value"]) for b in trailing]
    observed = float(latest["value"])
    expected = float(statistics.median(trailing_vals))
    mad = float(statistics.median([abs(x - expected) for x in trailing_vals]))

    direction = "up" if observed > expected else ("down" if observed < expected else "none")
    expected_is_zero = expected == 0.0
    pct_change: float | None = (
        None
        if expected_is_zero
        else round(((observed - expected) / abs(expected)) * 100.0, 4)
    )

    rules_applied: list[str] = []
    mad_zero_fallback = mad == 0.0
    robust_z: float | None = None

    if mad_zero_fallback:
        rules_applied.append(
            "MAD is 0 in trailing window; fell back to comparing against min_pct_change only."
        )
        if expected_is_zero:
            is_alert = False
            rules_applied.append(
                "Expected is 0; percentage change is undefined, so no alert fired."
            )
        else:
            assert pct_change is not None
            is_alert = (direction != "none") and (abs(pct_change) >= min_pct_change)
            rules_applied.append(
                f"|pct_change| ({abs(pct_change):.2f}%) >= min_pct_change ({min_pct_change}%): {is_alert}"
            )
    else:
        robust_z = round(0.6745 * (observed - expected) / mad, 4)
        rules_applied.append(
            f"|robust_z| ({abs(robust_z):.2f}) >= z_threshold ({z_threshold}): {abs(robust_z) >= z_threshold}"
        )
        if expected_is_zero:
            is_alert = (observed != 0.0) and (abs(robust_z) >= z_threshold)
            rules_applied.append(
                "Expected is 0; percentage change is undefined (alert gated by z_threshold and observed != 0)."
            )
        else:
            assert pct_change is not None
            is_alert = (abs(robust_z) >= z_threshold) and (abs(pct_change) >= min_pct_change)
            rules_applied.append(
                f"|pct_change| ({abs(pct_change):.2f}%) >= min_pct_change ({min_pct_change}%): {abs(pct_change) >= min_pct_change}"
            )

    if partial_skipped:
        rules_applied.append(
            f"Skipped partial trailing period {partial_skipped['period_start']}..{partial_skipped['period_end']}."
        )

    return {
        "status": "alert" if is_alert else "normal",
        "alert": is_alert,
        "latest_period": latest,
        "previous_period": previous,
        "observed": round(observed, 6),
        "expected": round(expected, 6),
        "mad": round(mad, 6),
        "robust_z": robust_z,
        "pct_change": pct_change,
        "direction": direction if is_alert else None,
        "mad_zero_fallback": mad_zero_fallback,
        "expected_is_zero": expected_is_zero,
        "series_used": series_used,
        "partial_skipped": partial_skipped,
        "rules_applied": rules_applied,
    }
