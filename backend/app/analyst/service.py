import copy
import re
import time
import uuid
from typing import Any

import pandas as pd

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
from app.validation import parse_stored_bytes
from app.verification.evidence import build_evidence
from app.verification.numbers import check_numbers_in_answer
from app.verification.percent import check_percentage_change
from app.verification.recompute import run_independent_recomputation
from app.verification.spec import extract_analysis_spec
from app.verification.status import combine_verification_checks
from app.verification.uncertainty import build_uncertainty_notes


def _inject_answer_fault(answer_text: str) -> str:
    """Dev-only: corrupt one number in answer_text to test number check failure."""
    m = re.search(r"-?\d+(?:,\d+)*(?:\.\d+)?", answer_text)
    if not m:
        return f"{answer_text} (corrupted: 999999.99)"
    try:
        orig = float(m.group(0).replace(",", ""))
        corrupted = f"{orig + 9999.0:.2f}"
    except ValueError:
        corrupted = "999999.99"
    return answer_text[: m.start()] + corrupted + answer_text[m.end() :]


def _inject_result_fault(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dev-only: corrupt one numeric cell in result rows to test recomputation failure."""
    mutated = copy.deepcopy(rows)
    for row in mutated:
        for k, v in row.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                row[k] = float(v) + 9999.0
                return mutated
    return mutated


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
    run_id: str | None = None,
    dataset_name: str = "dataset",
    version_no: int = 1,
    quality_issues: list[dict[str, Any]] | None = None,
    fault_injection: str | None = None,
    original_df: pd.DataFrame | None = None,
    metric_definitions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run NL -> SQL -> validate -> execute -> answer -> verify pipeline."""
    overall_start = time.perf_counter()
    effective_run_id = run_id or str(uuid.uuid4())
    system_prompt, messages = build_sql_prompt(
        table_name=table_name,
        schema_json=schema_json,
        sample_rows=sample_rows,
        question=question,
        history_turns=history_turns,
        metric_definitions=metric_definitions,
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
            "id": effective_run_id,
            "question": question,
            "generated_sql": last_sql,
            "result_json": None,
            "answer_text": f"I could not answer this question. {reason}",
            "verification_status": "failed",
            "verification_json": {
                "status": "failed",
                "error": reason,
                "checks": {},
                "uncertainty_notes": [],
            },
            "evidence_json": None,
            "error": reason,
            "duration_ms": duration_ms,
        }

    result_rows = exec_result.rows
    chart = suggest_chart(exec_result.columns, result_rows)
    result_json: dict[str, Any] = {
        "columns": exec_result.columns,
        "rows": result_rows,
        "row_count": exec_result.row_count,
        "truncated": exec_result.truncated,
        "chart": chart,
    }

    ans_system, ans_messages = build_answer_prompt(
        question=question,
        generated_sql=last_sql or "",
        columns=exec_result.columns,
        rows=result_rows,
        row_count=exec_result.row_count,
        truncated=exec_result.truncated,
    )

    try:
        answer_text = llm_client.generate(ans_system, ans_messages)
    except LLMError as exc:
        duration_ms = int((time.perf_counter() - overall_start) * 1000)
        err_msg = f"Query succeeded, but answer generation failed: {exc}"
        return {
            "id": effective_run_id,
            "question": question,
            "generated_sql": last_sql,
            "result_json": result_json,
            "answer_text": err_msg,
            "verification_status": "failed",
            "verification_json": {
                "status": "failed",
                "error": err_msg,
                "checks": {},
                "uncertainty_notes": [],
            },
            "evidence_json": None,
            "error": err_msg,
            "duration_ms": duration_ms,
        }

    # Dev-only fault injection (Phase 4)
    fi_mode = (fault_injection or "").strip().lower()
    if fi_mode == "answer":
        answer_text = _inject_answer_fault(answer_text)
    elif fi_mode == "result":
        result_rows = _inject_result_fault(result_rows)
        result_json["rows"] = result_rows

    # Deterministic evidence + Phase 4 verification (never lose the run on crash)
    evidence_json: dict[str, Any] | None = None
    try:
        evidence_json = build_evidence(
            run_id=effective_run_id,
            dataset_name=dataset_name,
            version_no=version_no,
            validated_sql=last_sql or "",
            result_columns=exec_result.columns,
            row_count=exec_result.row_count,
            truncated=exec_result.truncated,
        )
        uncertainty_notes = build_uncertainty_notes(
            question=question,
            version_no=version_no,
            truncated=exec_result.truncated,
            columns_used=evidence_json.get("columns_used", []),
            quality_issues=quality_issues,
        )
        check_a = check_numbers_in_answer(answer_text, result_rows)
        check_b = check_percentage_change(answer_text, result_rows)

        df_for_recompute = (
            original_df
            if original_df is not None
            else parse_stored_bytes(filename, file_bytes)
        )
        spec = extract_analysis_spec(
            llm_client=llm_client,
            schema_json=schema_json,
            sample_rows=sample_rows,
            question=question,
            metric_definitions=metric_definitions,
        )
        check_c = run_independent_recomputation(
            df=df_for_recompute,
            spec=spec,
            duckdb_rows=result_rows,
            metric_definitions=metric_definitions,
        )
        if check_c.get("metric_used"):
            evidence_json["metric_used"] = check_c["metric_used"]

        verification_status, verification_json = combine_verification_checks(
            check_a, check_b, check_c, uncertainty_notes=uncertainty_notes
        )
    except Exception as exc:
        verification_status = "failed"
        verification_json = {
            "status": "failed",
            "error": f"Verification error: {exc}",
            "checks": {},
            "uncertainty_notes": [],
        }

    duration_ms = int((time.perf_counter() - overall_start) * 1000)
    return {
        "id": effective_run_id,
        "question": question,
        "generated_sql": last_sql,
        "result_json": result_json,
        "answer_text": answer_text,
        "verification_status": verification_status,
        "verification_json": verification_json,
        "evidence_json": evidence_json,
        "error": None,
        "duration_ms": duration_ms,
    }
