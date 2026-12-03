import json
import re
from typing import Any

from app.metrics import render_metric_plain_text


def strip_sql_fences(raw_text: str) -> str:
    """Defensively strip markdown code fences and surrounding whitespace from LLM SQL output."""
    text = (raw_text or "").strip()
    fence_match = re.match(
        r"^```(?:sql|duckdb)?\s*\n?(.*?)\n?```$",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if fence_match:
        text = fence_match.group(1).strip()
    return text.rstrip(";").strip() if text.endswith(";") and text.count(";") == 1 else text


def build_sql_prompt(
    table_name: str,
    schema_json: list[dict[str, Any]],
    sample_rows: list[dict[str, Any]],
    question: str,
    history_turns: list[dict[str, Any]] | None = None,
    metric_definitions: list[dict[str, Any]] | None = None,
) -> tuple[str, list[dict[str, str]]]:
    """Build system prompt and messages for NL-to-DuckDB-SQL generation.

    Privacy (NFR-4): Only table name, column names/types, and the first 5 sample rows are sent.
    """
    limited_samples = (sample_rows or [])[:5]
    schema_lines = "\n".join(
        f'- "{col.get("name")}" ({col.get("dtype")})' for col in schema_json
    )

    metrics_block = ""
    if metric_definitions:
        rendered = "\n".join(
            f"- {render_metric_plain_text(m['name'], m.get('description', ''), m['definition_json'])}"
            for m in metric_definitions
        )
        metrics_block = (
            "\nBusiness definitions:\n"
            f"{rendered}\n"
            "When the question mentions any of these metric names, you MUST apply its exact aggregation, column, and filters.\n"
        )

    system_prompt = (
        "You are an expert DuckDB SQL data analyst.\n"
        f'The dataset is loaded in a single DuckDB table named "{table_name}".\n\n'
        "Columns:\n"
        f"{schema_lines}\n"
        f"{metrics_block}\n"
        "First 5 sample rows (JSON):\n"
        f"{json.dumps(limited_samples, default=str)}\n\n"
        "Rules:\n"
        f'1. Return EXACTLY ONE DuckDB SQL SELECT query (CTEs with WITH are allowed) querying ONLY "{table_name}".\n'
        "2. Return ONLY raw SQL. Do NOT include markdown code fences, explanations, or prose.\n"
        "3. Never use DDL, DML, COPY, ATTACH, PRAGMA, INSTALL, LOAD, SET, or file/table functions like read_csv or glob.\n"
        "4. Always double-quote column names that contain spaces or special characters.\n"
        "5. If the question cannot be answered from the given columns, return a SELECT query that cannot succeed or explain nothing—still output only SQL."
    )

    messages: list[dict[str, str]] = []
    for turn in (history_turns or [])[-4:]:
        q = (turn.get("question") or "").strip()
        sql = (turn.get("generated_sql") or "").strip()
        ans = (turn.get("answer_text") or "").strip()
        if q:
            messages.append({"role": "user", "content": q})
            assistant_summary = f"SQL: {sql}\nAnswer: {ans}" if sql else ans
            if assistant_summary.strip():
                messages.append({"role": "assistant", "content": assistant_summary})

    messages.append({"role": "user", "content": question.strip()})
    return system_prompt, messages


def build_answer_prompt(
    question: str,
    generated_sql: str,
    columns: list[str],
    rows: list[dict[str, Any]],
    row_count: int,
    truncated: bool,
) -> tuple[str, list[dict[str, str]]]:
    """Build system prompt and messages for plain-English answer synthesis from executed rows."""
    # Cap rows passed to answer synthesis to keep prompt concise while preserving accuracy
    preview_for_answer = rows[:100]
    system_prompt = (
        "You are a precise data analyst summarizing SQL query results.\n"
        "Rules:\n"
        "1. Write a short, clear plain-English answer to the user's question using ONLY the executed query results below.\n"
        "2. Do NOT invent, estimate, or use any numbers that are not explicitly present in the executed result rows.\n"
        "3. If the result is empty, state clearly that no matching rows were found.\n"
        "4. Keep the answer concise (1-4 sentences)."
    )

    user_content = (
        f"Question: {question}\n"
        f"Executed SQL: {generated_sql}\n"
        f"Columns: {json.dumps(columns)}\n"
        f"Total returned rows: {row_count} (truncated={truncated})\n"
        f"Result rows (JSON): {json.dumps(preview_for_answer, default=str)}"
    )
    return system_prompt, [{"role": "user", "content": user_content}]
