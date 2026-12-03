"""Benchmark question loader with strict non-null ground-truth validation."""

import json
from pathlib import Path
from typing import Any


def load_questions(questions_path: Path) -> list[dict[str, Any]]:
    """Load benchmark questions and fail loudly if any expected value is null."""
    if not questions_path.exists():
        raise FileNotFoundError(f"Questions file not found: {questions_path}")

    raw = json.loads(questions_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or len(raw) == 0:
        raise ValueError(f"Questions file must be a non-empty JSON list: {questions_path}")

    normalized: list[dict[str, Any]] = []
    null_ids: list[Any] = []

    for item in raw:
        qid = item.get("id")
        if "expected_rows" in item and item["expected_rows"] is not None:
            exp_type = "rows"
            exp_val = None
            exp_rows = item["expected_rows"]
        elif "expected_value" in item and item["expected_value"] is not None:
            exp_type = "scalar"
            exp_val = item["expected_value"]
            exp_rows = None
        elif "expected" in item and item["expected"] is not None:
            exp = item["expected"]
            if isinstance(exp, list):
                exp_type = "rows"
                exp_val = None
                exp_rows = exp
            else:
                exp_type = "scalar"
                exp_val = exp
                exp_rows = None
        else:
            null_ids.append(qid)
            continue

        normalized.append(
            {
                "id": qid,
                "category": item.get("category", "unknown"),
                "question": item["question"],
                "expected_type": exp_type,
                "expected_value": exp_val,
                "expected_rows": exp_rows,
                "expected_column": item.get("expected_column"),
            }
        )

    if null_ids:
        raise ValueError(
            f"Questions {null_ids} have null expected values in {questions_path}. "
            "Fill in all ground-truth expected values before running evaluation."
        )

    return normalized
