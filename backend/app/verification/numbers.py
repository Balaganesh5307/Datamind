"""Check A: Number check against executed SQL result values.

Extraction & ignore rules (documented):
1. Masks ISO dates (YYYY-MM-DD), slash dates (MM/DD/YYYY, DD/MM/YYYY),
   and "Month DD, YYYY" / "YYYY" in date contexts before extracting numbers.
2. Masks list ordinals at line starts (e.g. "1. ", "2) ").
3. Masks non-claim framing phrases: "top <N>", "first <N> rows", "last <N> rows",
   and "showing <N> of <M> rows".
4. Parses currency symbols ($, ₹, €, £, ¥), standard & Indian comma grouping
   (e.g. 1,23,456.78), negative signs, decimals, and trailing '%'.
5. Matches each extracted number against any numeric value in the executed result
   within 0.5% relative tolerance or rounding to the displayed decimal precision.
"""

import math
import re
from typing import Any

DATE_PATTERNS = [
    re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}\b"),
    re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b"),
    re.compile(
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
        r"\s+\d{1,2}(?:,\s*\d{4})?\b",
        re.IGNORECASE,
    ),
]

ORDINAL_PATTERN = re.compile(r"(?:^|\n)\s*\d+[.)]\s+")
NON_CLAIM_PHRASE_PATTERNS = [
    re.compile(r"\b(?:top|bottom|first|last)\s+\d+\b", re.IGNORECASE),
    re.compile(r"\bshowing\s+\d+(?:\s+of\s+\d+)?\s+rows?\b", re.IGNORECASE),
    re.compile(r"\b\d+\s+sample\s+rows?\b", re.IGNORECASE),
]

NUMBER_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"(?P<sign>-)?"
    r"(?:[$₹€£¥]\s*)?"
    r"(?P<num>\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<pct>\s*%)?"
    r"(?![A-Za-z0-9_])"
)


def _mask_ignored_spans(text: str) -> str:
    masked = text
    for pat in DATE_PATTERNS + [ORDINAL_PATTERN] + NON_CLAIM_PHRASE_PATTERNS:
        masked = pat.sub(lambda m: " " * len(m.group(0)), masked)
    return masked


def _decimal_places(num_str: str) -> int:
    if "." not in num_str:
        return 0
    return len(num_str.split(".", 1)[1])


def _collect_result_numbers(rows: list[dict[str, Any]]) -> list[float]:
    values: list[float] = []
    for row in rows:
        for val in row.values():
            if isinstance(val, bool) or val is None:
                continue
            if isinstance(val, (int, float)):
                f = float(val)
                if not (math.isnan(f) or math.isinf(f)):
                    values.append(f)
            elif isinstance(val, str):
                cleaned = val.replace(",", "").strip()
                try:
                    f = float(cleaned)
                    if not (math.isnan(f) or math.isinf(f)):
                        values.append(f)
                except ValueError:
                    pass
    return values


def _matches_value(claimed: float, decimals: int, is_pct: bool, result_vals: list[float]) -> float | None:
    candidates = [claimed]
    if is_pct:
        candidates.append(claimed / 100.0)

    precision_tol = 0.5 * (10 ** (-decimals)) + 1e-9

    for rv in result_vals:
        for cand in candidates:
            rel_tol = 0.005 * max(abs(rv), 1e-12)
            if abs(cand - rv) <= max(rel_tol, precision_tol):
                return rv
            if round(rv, decimals) == round(cand, decimals) and abs(cand - rv) <= precision_tol:
                return rv
    return None


def check_numbers_in_answer(
    answer_text: str,
    result_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Verify that every claimed number in answer_text appears in result_rows."""
    if not answer_text or not answer_text.strip():
        return {
            "status": "pass",
            "checked_count": 0,
            "items": [],
            "details": "No text to check.",
        }

    masked = _mask_ignored_spans(answer_text)
    result_vals = _collect_result_numbers(result_rows)

    items: list[dict[str, Any]] = []
    all_passed = True

    for match in NUMBER_TOKEN_RE.finditer(masked):
        raw = match.group(0).strip()
        num_part = match.group("num").replace(",", "")
        sign = -1.0 if match.group("sign") else 1.0
        is_pct = bool(match.group("pct"))

        try:
            value = sign * float(num_part)
        except ValueError:
            continue

        decimals = _decimal_places(num_part)
        matched = _matches_value(value, decimals, is_pct, result_vals)
        passed = matched is not None
        if not passed:
            all_passed = False

        items.append(
            {
                "raw": raw,
                "value": value,
                "matched_value": matched,
                "passed": passed,
            }
        )

    status = "pass" if all_passed else "fail"
    failed_count = sum(1 for item in items if not item["passed"])
    details = (
        f"All {len(items)} number(s) matched executed results."
        if all_passed
        else f"{failed_count} of {len(items)} number(s) could not be matched to executed results."
    )

    return {
        "status": status,
        "checked_count": len(items),
        "items": items,
        "details": details,
    }
