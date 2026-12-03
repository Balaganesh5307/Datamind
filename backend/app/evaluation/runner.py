"""Evaluation runner with hard LLM call budget and rate limiting."""

import time
from typing import Any

from app.analyst.service import run_analysis_question
from app.evaluation.judge import judge_answer_text, judge_result
from app.llm.client import LLMClient, LLMError


class BudgetExceededError(LLMError):
    """Raised when --max-llm-calls is reached."""


class BudgetedLLMClient(LLMClient):
    """Wraps an LLMClient to enforce a hard call cap, rate limit, and call counting."""

    def __init__(
        self,
        inner: LLMClient,
        max_calls: int = 500,
        min_interval_seconds: float = 0.0,
    ) -> None:
        self.inner = inner
        self.max_calls = max_calls
        self.min_interval_seconds = min_interval_seconds
        self.total_calls = 0
        self._last_call_ts = 0.0

    def generate(self, system_prompt: str, messages: list[dict[str, str]]) -> str:
        if self.total_calls >= self.max_calls:
            raise BudgetExceededError(
                f"Hard LLM call cap reached ({self.max_calls} calls)."
            )

        if self.min_interval_seconds > 0 and self._last_call_ts > 0:
            elapsed = time.perf_counter() - self._last_call_ts
            if elapsed < self.min_interval_seconds:
                time.sleep(self.min_interval_seconds - elapsed)

        self.total_calls += 1
        self._last_call_ts = time.perf_counter()
        return self.inner.generate(system_prompt, messages)


def run_benchmark_pipeline(
    questions: list[dict[str, Any]],
    file_bytes: bytes,
    filename: str,
    table_name: str,
    schema_json: list[dict[str, Any]],
    sample_rows: list[dict[str, Any]],
    llm_client: LLMClient,
    runs_per_question: int = 3,
    max_llm_calls: int = 500,
    rate_limit_seconds: float = 0.0,
    model_name: str = "unknown",
    temperature: float = 0.1,
    original_df: Any = None,
) -> list[dict[str, Any]]:
    """Run each benchmark question N times through the real pipeline and judge each run."""
    budgeted = BudgetedLLMClient(
        inner=llm_client,
        max_calls=max_llm_calls,
        min_interval_seconds=rate_limit_seconds,
    )

    records: list[dict[str, Any]] = []

    for q_item in questions:
        for run_idx in range(runs_per_question):
            calls_before = budgeted.total_calls
            outcome = run_analysis_question(
                llm_client=budgeted,
                file_bytes=file_bytes,
                filename=filename,
                table_name=table_name,
                schema_json=schema_json,
                sample_rows=sample_rows,
                question=q_item["question"],
                dataset_name="benchmark",
                version_no=1,
                original_df=original_df,
            )
            calls_used = budgeted.total_calls - calls_before

            res_ok, res_reason, res_ambiguous = judge_result(q_item, outcome.get("result_json"))
            ans_ok, ans_detail = judge_answer_text(q_item, outcome.get("answer_text"))

            ver_json = outcome.get("verification_json") or {}
            checks = ver_json.get("checks") or {}
            check_outcomes = {
                k: (v.get("status") if isinstance(v, dict) else None)
                for k, v in checks.items()
            }

            records.append(
                {
                    "question_id": q_item["id"],
                    "category": q_item["category"],
                    "question": q_item["question"],
                    "run_index": run_idx,
                    "generated_sql": outcome.get("generated_sql"),
                    "result_json": outcome.get("result_json"),
                    "answer_text": outcome.get("answer_text"),
                    "verification_status": outcome.get("verification_status"),
                    "check_outcomes": check_outcomes,
                    "verification_json": ver_json,
                    "model_name": model_name,
                    "temperature": temperature,
                    "duration_ms": outcome.get("duration_ms"),
                    "llm_call_count": calls_used,
                    "error": outcome.get("error"),
                    "result_correct": res_ok,
                    "result_ambiguous": res_ambiguous,
                    "judge_reason": res_reason,
                    "answer_text_correct": ans_ok,
                    "answer_judge_detail": ans_detail,
                    "expected_type": q_item["expected_type"],
                    "expected_value": q_item["expected_value"],
                    "expected_rows": q_item["expected_rows"],
                    "expected_column": q_item.get("expected_column"),
                }
            )

    return records
