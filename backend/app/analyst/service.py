import time
from typing import Any

from app.analyst.chart import suggest_chart
from app.analyst.executor import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_RESULT_ROWS,
    QueryExecutionError,
    QueryTimeoutError,
    run_sql_on_dataset_bytes,
)
from app.analyst.prompt import (
    build_answer_prompt,
    build_sql_prompt,
    strip_sql_fences,
)
from app.analyst.validator import SQLValidationError, validate_sql
from app.llm.client import LLMClient, LLMError


def run_analysis_question(
    llm_client: LLMClient,
    file_bytes: bytes,
    filename: str,
    table_name: str,
    schema_json: list[dict[str, Any]],
    sample_rows: list[dict[str, Any]],
    question: str,
    history_turns: list[dict[str, Any]] | None = None,
    max_retries: int = 2,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_rows: int = MAX_RESULT_ROWS,
) -> dict[str, Any]:
    """Run the NL -> SQL -> validate -> execute -> answer pipeline with up to 2 retries."""
    overall_start = time.perf_counter()
    system_prompt, messages = build_sql_prompt(
        table_name=table_name,
        schema_json=schema_json,
        sample_rows=sample_rows,
        question=question,
        history_turns=history_turns,
    )

    last_sql: str | None = None
    last_error: str | None = None
    exec_result = None

    for attempt in range(max_retries + 1):
        try:
            raw_reply = llm_client.generate(system_prompt, messages)
        except LLMError as exc:
            last_error = str(exc)
            break

        candidate_sql = strip_sql_fences(raw_reply)
        last_sql = candidate_sql

        try:
            validated_sql = validate_sql(candidate_sql, table_name)
            last_sql = validated_sql
        except SQLValidationError as exc:
            last_error = f"SQL validation failed: {exc}"
            if attempt < max_retries:
                messages.append({"role": "assistant", "content": candidate_sql})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your previous SQL failed validation with error: {exc}. "
                            "Fix it and return ONLY one valid DuckDB SELECT query."
                        ),
                    }
                )
                continue
            break

        try:
            exec_result = run_sql_on_dataset_bytes(
                file_bytes=file_bytes,
                filename=filename,
                table_name=table_name,
                sql=validated_sql,
                timeout_seconds=timeout_seconds,
                max_rows=max_rows,
            )
            last_error = None
            break
        except QueryTimeoutError as exc:
            last_error = str(exc)
            break
        except QueryExecutionError as exc:
            last_error = f"SQL execution error: {exc}"
            if attempt < max_retries:
                messages.append({"role": "assistant", "content": validated_sql})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your previous SQL failed during DuckDB execution with error: {exc}. "
                            "Fix it and return ONLY one valid DuckDB SELECT query."
                        ),
                    }
                )
                continue
            break

    if exec_result is None:
        duration_ms = int((time.perf_counter() - overall_start) * 1000)
        reason = last_error or "Unable to generate a valid query for this question."
        return {
            "question": question,
            "generated_sql": last_sql,
            "result_json": None,
            "answer_text": f"I could not answer this question. {reason}",
            "error": reason,
            "duration_ms": duration_ms,
        }

    chart = suggest_chart(exec_result.columns, exec_result.rows)
    result_json = {
        "columns": exec_result.columns,
        "rows": exec_result.rows,
        "row_count": exec_result.row_count,
        "truncated": exec_result.truncated,
        "chart": chart,
    }

    ans_system, ans_messages = build_answer_prompt(
        question=question,
        generated_sql=last_sql or "",
        columns=exec_result.columns,
        rows=exec_result.rows,
        row_count=exec_result.row_count,
        truncated=exec_result.truncated,
    )

    try:
        answer_text = llm_client.generate(ans_system, ans_messages)
    except LLMError as exc:
        duration_ms = int((time.perf_counter() - overall_start) * 1000)
        err_msg = f"Query succeeded, but answer generation failed: {exc}"
        return {
            "question": question,
            "generated_sql": last_sql,
            "result_json": result_json,
            "answer_text": err_msg,
            "error": err_msg,
            "duration_ms": duration_ms,
        }

    duration_ms = int((time.perf_counter() - overall_start) * 1000)
    return {
        "question": question,
        "generated_sql": last_sql,
        "result_json": result_json,
        "answer_text": answer_text,
        "error": None,
        "duration_ms": duration_ms,
    }
