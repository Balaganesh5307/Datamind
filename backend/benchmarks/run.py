"""Benchmark runner script for Phase 4 verification.

Usage (from backend/):
    python -m benchmarks.run --file path/to/Sample_Superstore.csv
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from app.analyst.service import run_analysis_question
from app.config import get_settings
from app.llm.client import GeminiClient
from app.validation import extract_preview_rows, parse_stored_bytes

DEFAULT_QUESTIONS_PATH = Path(__file__).resolve().parent / "questions.json"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase 4 benchmark questions.")
    parser.add_argument("--file", required=True, help="Path to benchmark CSV or XLSX file.")
    parser.add_argument(
        "--questions",
        default=str(DEFAULT_QUESTIONS_PATH),
        help="Path to questions JSON file.",
    )
    args = parser.parse_args()

    file_path = Path(args.file)
    raw_bytes = file_path.read_bytes()
    df = parse_stored_bytes(file_path.name, raw_bytes)
    df.columns = [str(c) for c in df.columns]
    schema_json = [{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns]
    sample_rows = extract_preview_rows(df, limit=5)

    questions = json.loads(Path(args.questions).read_text(encoding="utf-8"))
    settings = get_settings()
    llm_client = GeminiClient(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.gemini_timeout_seconds,
    )

    status_counts: Counter[str] = Counter()
    mismatches: list[dict] = []

    for item in questions:
        qid = item["id"]
        q = item["question"]
        expected = item.get("expected")

        outcome = run_analysis_question(
            llm_client=llm_client,
            file_bytes=raw_bytes,
            filename=file_path.name,
            table_name="benchmark_dataset",
            schema_json=schema_json,
            sample_rows=sample_rows,
            question=q,
            dataset_name=file_path.stem,
            version_no=1,
            fault_injection=settings.datamind_fault_injection,
            original_df=df,
        )

        status = outcome.get("verification_status") or "failed"
        status_counts[status] += 1
        print(f"[{qid:02d}] {status:18s} | {q}")

        if expected is not None:
            answer_text = outcome.get("answer_text") or ""
            if str(expected) not in answer_text:
                mismatches.append(
                    {"id": qid, "question": q, "expected": expected, "answer": answer_text}
                )

    print("\n--- Summary ---")
    for st in ("verified", "partially_verified", "failed"):
        print(f"{st}: {status_counts[st]}")
    print(f"mismatches (against non-null expected): {len(mismatches)}")
    for m in mismatches:
        print(f"  Mismatch [{m['id']}]: expected={m['expected']!r} got={m['answer']!r}")


if __name__ == "__main__":
    main()
