"""Deterministic uncertainty and data-quality caveat notes (no confidence scores)."""

import re
from typing import Any

CAUSAL_QUESTION_RE = re.compile(r"\b(?:why|cause|causes|reason|reasons|because)\b", re.IGNORECASE)


def build_uncertainty_notes(
    question: str,
    version_no: int,
    truncated: bool,
    columns_used: list[str],
    quality_issues: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Generate deterministic assumption and quality caveat notes."""
    notes: list[str] = [
        f"Computed on dataset version v{version_no}.",
        "SQL aggregate functions (SUM, AVG, MIN, MAX, COUNT(column)) ignore NULL values.",
    ]

    if truncated:
        notes.append(
            "Query result was truncated at the 10,000-row execution limit; totals/charts may be incomplete."
        )

    if quality_issues and columns_used:
        used_lower = {c.lower() for c in columns_used}
        seen_caveats: set[str] = set()
        for issue in quality_issues:
            col = issue.get("column")
            if col and col.lower() in used_lower:
                msg = f"Data quality note for '{col}': {issue.get('details', issue.get('issue_type'))}"
                if msg not in seen_caveats:
                    seen_caveats.add(msg)
                    notes.append(msg)

    if CAUSAL_QUESTION_RE.search(question or ""):
        notes.append("This shows what the data contains, not proven causes.")

    return notes
