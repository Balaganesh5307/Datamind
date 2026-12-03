"""Combine checks A, B, C into overall verification_status and verification_json."""

from typing import Any


def combine_verification_checks(
    check_a_numbers: dict[str, Any],
    check_b_percent: dict[str, Any],
    check_c_recompute: dict[str, Any],
    uncertainty_notes: list[str] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Return (verification_status, verification_json)."""
    a_status = check_a_numbers.get("status", "fail")
    b_status = check_b_percent.get("status", "not_applicable")
    c_status = check_c_recompute.get("status", "unsupported")

    if "fail" in (a_status, b_status, c_status):
        overall = "failed"
    elif (
        a_status == "pass"
        and b_status in ("pass", "not_applicable")
        and c_status == "pass"
    ):
        overall = "verified"
    else:
        overall = "partially_verified"

    report = {
        "status": overall,
        "checks": {
            "number_check": check_a_numbers,
            "percentage_change_check": check_b_percent,
            "independent_recomputation": check_c_recompute,
        },
        "uncertainty_notes": uncertainty_notes or [],
    }
    return overall, report
