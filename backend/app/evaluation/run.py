"""CLI entrypoint for the evaluation harness.

Usage (from backend/):
    python -m app.evaluation.run --file path/to/dataset.csv --runs 3 --max-llm-calls 500 --experiment all
    python -m app.evaluation.run --dry-run --runs 2 --experiment all
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from app.config import get_settings
from app.evaluation.experiment_c import run_experiment_c
from app.evaluation.experiments_ab import compute_experiment_a, compute_experiment_b
from app.evaluation.loader import load_questions
from app.evaluation.report import get_git_commit, sha256_bytes, write_evaluation_reports
from app.evaluation.runner import run_benchmark_pipeline
from app.llm.client import FakeLLMClient, GeminiClient, LLMClient
from app.validation import extract_preview_rows, parse_stored_bytes

DEFAULT_QUESTIONS_PATH = Path(__file__).resolve().parents[2] / "benchmarks" / "questions.json"
DEFAULT_RESULTS_ROOT = Path(__file__).resolve().parents[2] / "benchmarks" / "results"

DRY_RUN_CSV = b"region,category,order_date,sales\nNorth,Tech,2026-01-01,100\nSouth,Office,2026-01-02,250\nNorth,Office,2026-01-03,50\n"
DRY_RUN_QUESTIONS = [
    {
        "id": 1,
        "category": "total",
        "question": "What is the total sales?",
        "expected_type": "scalar",
        "expected_value": 400.0,
        "expected_rows": None,
    },
    {
        "id": 2,
        "category": "group_by",
        "question": "What are the total sales by region?",
        "expected_type": "rows",
        "expected_value": None,
        "expected_rows": [{"region": "North", "total": 150.0}, {"region": "South", "total": 250.0}],
    },
    {
        "id": 3,
        "category": "filter",
        "question": "What is the total sales in North?",
        "expected_type": "scalar",
        "expected_value": 150.0,
        "expected_rows": None,
    },
]


def _build_dry_run_llm(table_name: str) -> FakeLLMClient:
    def _handler(system_prompt: str, messages: list[dict[str, str]]) -> str:
        last_user = messages[-1]["content"].lower()
        if "summarizing sql query results" in system_prompt.lower():
            if "by region" in last_user:
                return "North had total sales of 150 and South had 250."
            if "in north" in last_user:
                return "Total sales in North is 150."
            return "Total sales is 400."

        if "strict json query specification" in system_prompt.lower():
            if "by region" in last_user:
                return '{"supported": true, "operation": "sum", "column": "sales", "group_by": "region"}'
            if "in north" in last_user:
                return '{"supported": true, "operation": "sum", "column": "sales", "filters": [{"column": "region", "op": "eq", "value": "North"}]}'
            return '{"supported": true, "operation": "sum", "column": "sales"}'

        if "by region" in last_user:
            return f'SELECT region, SUM(sales) AS total_sales FROM "{table_name}" GROUP BY region'
        if "in north" in last_user:
            return f"SELECT SUM(sales) AS total_sales FROM \"{table_name}\" WHERE region = 'North'"
        return f'SELECT SUM(sales) AS total_sales FROM "{table_name}"'

    return FakeLLMClient(handler=_handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run DataMind AI evaluation experiments.")
    parser.add_argument("--file", help="Path to benchmark CSV or XLSX file.")
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS_PATH), help="Path to questions JSON.")
    parser.add_argument("--runs", type=int, default=3, help="Runs per question (N).")
    parser.add_argument("--max-llm-calls", type=int, default=500, help="Hard LLM call cap.")
    parser.add_argument("--rate-limit", type=float, default=0.2, help="Min seconds between LLM calls.")
    parser.add_argument("--experiment", choices=["A", "B", "C", "all"], default="all")
    parser.add_argument("--dry-run", action="store_true", help="Use deterministic FakeLLMClient.")
    parser.add_argument("--out-dir", help="Optional custom output directory.")
    args = parser.parse_args()

    table_name = "benchmark_dataset"
    settings = get_settings()

    if args.dry_run and not args.file:
        raw_bytes = DRY_RUN_CSV
        filename = "dry_run.csv"
        df = parse_stored_bytes(filename, raw_bytes)
        questions = DRY_RUN_QUESTIONS
        llm_client: LLMClient = _build_dry_run_llm(table_name)
        model_name = "fake-dry-run"
        rate_limit = 0.0
    else:
        if not args.file:
            raise ValueError("--file is required unless --dry-run is used.")
        file_path = Path(args.file)
        raw_bytes = file_path.read_bytes()
        filename = file_path.name
        df = parse_stored_bytes(filename, raw_bytes)
        questions = load_questions(Path(args.questions))
        if args.dry_run:
            llm_client = _build_dry_run_llm(table_name)
            model_name = "fake-dry-run"
            rate_limit = 0.0
        else:
            llm_client = GeminiClient(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                timeout_seconds=settings.gemini_timeout_seconds,
            )
            model_name = settings.gemini_model
            rate_limit = args.rate_limit

    df.columns = [str(c) for c in df.columns]
    schema_json = [{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns]
    sample_rows = extract_preview_rows(df, limit=5)

    runs = run_benchmark_pipeline(
        questions=questions,
        file_bytes=raw_bytes,
        filename=filename,
        table_name=table_name,
        schema_json=schema_json,
        sample_rows=sample_rows,
        llm_client=llm_client,
        runs_per_question=args.runs,
        max_llm_calls=args.max_llm_calls,
        rate_limit_seconds=rate_limit,
        model_name=model_name,
        temperature=0.1,
        original_df=df,
    )

    exp_a = compute_experiment_a(runs) if args.experiment in ("A", "all") else None
    exp_b = compute_experiment_b(runs, df=df) if args.experiment in ("B", "all") else None
    exp_c = (
        run_experiment_c(
            runs=runs,
            file_bytes=raw_bytes,
            filename=filename,
            table_name=table_name,
            schema_json=schema_json,
            df=df,
        )
        if args.experiment in ("C", "all")
        else None
    )

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.out_dir) if args.out_dir else (DEFAULT_RESULTS_ROOT / ts)
    metadata = {
        "model_name": model_name,
        "temperature": 0.1,
        "runs_per_question": args.runs,
        "max_llm_calls": args.max_llm_calls,
        "dataset_filename": filename,
        "dataset_sha256": sha256_bytes(raw_bytes),
        "git_commit": get_git_commit(),
        "dry_run": args.dry_run,
        "experiment": args.experiment,
    }

    written = write_evaluation_reports(
        out_dir=out_dir,
        metadata=metadata,
        runs=runs,
        exp_a=exp_a,
        exp_b=exp_b,
        exp_c=exp_c,
    )
    print(f"Evaluation results written to: {written}")


if __name__ == "__main__":
    main()
