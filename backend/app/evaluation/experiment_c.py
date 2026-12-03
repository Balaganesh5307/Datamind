"""Experiment C: Controlled fault injection (answer, result, and SQL AST mutations)."""

import copy
import re
from typing import Any

import sqlglot
from sqlglot import exp

from app.analyst.executor import QueryExecutionError, QueryTimeoutError, run_sql_on_dataset_bytes
from app.verification.numbers import NUMBER_TOKEN_RE, _mask_ignored_spans, check_numbers_in_answer
from app.verification.percent import check_percentage_change
from app.verification.recompute import run_independent_recomputation
from app.verification.spec import AnalysisSpec
from app.verification.status import combine_verification_checks


def mutate_answer_scale(answer_text: str, factor: float) -> str | None:
    """Scale the first claimed number in answer_text by `factor` (e.g. 1.01 or 1.10)."""
    masked = _mask_ignored_spans(answer_text)
    m = NUMBER_TOKEN_RE.search(masked)
    if not m:
        return None
    num_str = m.group("num").replace(",", "")
    sign = -1.0 if m.group("sign") else 1.0
    try:
        orig = sign * float(num_str)
    except ValueError:
        return None
    if orig == 0:
        new_val = factor - 1.0
    else:
        new_val = orig * factor
    decimals = len(num_str.split(".", 1)[1]) if "." in num_str else 2
    replacement = f"{new_val:.{decimals}f}"
    return answer_text[: m.start()] + replacement + answer_text[m.end() :]


def mutate_answer_digit_swap(answer_text: str) -> str | None:
    """Swap two adjacent distinct digits in the first claimed multi-digit number."""
    masked = _mask_ignored_spans(answer_text)
    m = NUMBER_TOKEN_RE.search(masked)
    if not m:
        return None
    raw = m.group("num")
    chars = list(raw)
    digit_positions = [i for i, ch in enumerate(chars) if ch.isdigit()]
    if len(digit_positions) < 2:
        return None
    swapped = False
    for idx in range(len(digit_positions) - 1):
        p1, p2 = digit_positions[idx], digit_positions[idx + 1]
        if chars[p1] != chars[p2]:
            chars[p1], chars[p2] = chars[p2], chars[p1]
            swapped = True
            break
    if not swapped:
        # All digits identical (e.g. "111"): bump the last digit
        last = digit_positions[-1]
        chars[last] = str((int(chars[last]) + 1) % 10)
    new_num = (m.group("sign") or "") + "".join(chars) + (m.group("pct") or "")
    return answer_text[: m.start()] + new_num + answer_text[m.end() :]


def mutate_result_scale(rows: list[dict[str, Any]], factor: float) -> list[dict[str, Any]] | None:
    """Scale the first numeric value in result rows by `factor`."""
    mutated = copy.deepcopy(rows)
    for row in mutated:
        for k, v in row.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                row[k] = (factor - 1.0) if v == 0 else round(float(v) * factor, 6)
                return mutated
    return None


def mutate_sql_swap_agg(sql: str) -> str | None:
    """Swap aggregate function in SQL AST (SUM <-> AVG, COUNT -> MIN, etc.)."""
    try:
        stmt = sqlglot.parse_one(sql, read="duckdb")
    except Exception:
        return None

    changed = False
    for node in list(stmt.walk()):
        if isinstance(node, exp.Sum):
            node.replace(exp.Avg(this=node.this.copy()))
            changed = True
            break
        if isinstance(node, exp.Avg):
            node.replace(exp.Sum(this=node.this.copy()))
            changed = True
            break
        if isinstance(node, exp.Count):
            node.replace(exp.Min(this=node.this.copy()))
            changed = True
            break
        if isinstance(node, exp.Min):
            node.replace(exp.Max(this=node.this.copy()))
            changed = True
            break
        if isinstance(node, exp.Max):
            node.replace(exp.Min(this=node.this.copy()))
            changed = True
            break

    return stmt.sql(dialect="duckdb") if changed else None


def mutate_sql_drop_where(sql: str) -> str | None:
    """Drop the WHERE clause from a SELECT statement."""
    try:
        stmt = sqlglot.parse_one(sql, read="duckdb")
    except Exception:
        return None

    where = stmt.find(exp.Where)
    if where is None:
        return None
    where.parent.set("where", None)
    return stmt.sql(dialect="duckdb")


def mutate_sql_change_filter_col(sql: str, schema_cols: list[str]) -> str | None:
    """Replace the first column referenced inside WHERE with another column from schema."""
    try:
        stmt = sqlglot.parse_one(sql, read="duckdb")
    except Exception:
        return None

    where = stmt.find(exp.Where)
    if where is None:
        return None

    col_node = where.find(exp.Column)
    if col_node is None:
        return None

    orig = col_node.name
    alt = next((c for c in schema_cols if c.lower() != orig.lower()), None)
    if not alt:
        return None

    col_node.set("this", exp.to_identifier(alt))
    return stmt.sql(dialect="duckdb")


def mutate_sql_change_groupby_col(sql: str, schema_cols: list[str]) -> str | None:
    """Replace the first GROUP BY column (and matching SELECT column) with another column."""
    try:
        stmt = sqlglot.parse_one(sql, read="duckdb")
    except Exception:
        return None

    grp = stmt.find(exp.Group)
    if grp is None or not grp.expressions:
        return None

    grp_col = grp.expressions[0].find(exp.Column) if not isinstance(grp.expressions[0], exp.Column) else grp.expressions[0]
    if grp_col is None:
        return None

    orig = grp_col.name
    alt = next((c for c in schema_cols if c.lower() != orig.lower()), None)
    if not alt:
        return None

    for c_node in stmt.find_all(exp.Column):
        if c_node.name.lower() == orig.lower():
            c_node.set("this", exp.to_identifier(alt))

    return stmt.sql(dialect="duckdb")


def _verify_mutated(
    answer_text: str,
    rows: list[dict[str, Any]],
    df: Any,
    spec_dict: dict[str, Any] | None,
) -> str:
    check_a = check_numbers_in_answer(answer_text, rows)
    check_b = check_percentage_change(answer_text, rows)
    if spec_dict:
        spec = AnalysisSpec.model_validate(spec_dict)
        check_c = run_independent_recomputation(df=df, spec=spec, duckdb_rows=rows)
    else:
        check_c = {"status": "unsupported"}
    status, _ = combine_verification_checks(check_a, check_b, check_c)
    return status


def run_experiment_c(
    runs: list[dict[str, Any]],
    file_bytes: bytes,
    filename: str,
    table_name: str,
    schema_json: list[dict[str, Any]],
    df: Any,
) -> dict[str, Any]:
    """Run controlled fault-injection mutations on copies of otherwise-correct runs."""
    schema_cols = [str(c["name"]) for c in schema_json if c.get("name")]
    clean_runs = [
        r
        for r in runs
        if r.get("result_correct")
        and r.get("answer_text_correct")
        and r.get("verification_status") in ("verified", "partially_verified")
    ]

    records: list[dict[str, Any]] = []
    skipped_by_mutation: dict[str, int] = {}
    skipped_by_category: dict[str, int] = {}
    all_mutation_types = [
        "answer_plus_1pct",
        "answer_plus_10pct",
        "answer_digit_swap",
        "result_plus_1pct",
        "result_plus_10pct",
        "sql_swap_agg",
        "sql_drop_where",
        "sql_change_filter_col",
        "sql_change_groupby_col",
    ]

    for r in clean_runs:
        qid = r["question_id"]
        cat = r["category"]
        run_idx = r["run_index"]
        orig_ans = r.get("answer_text") or ""
        orig_rows = (r.get("result_json") or {}).get("rows") or []
        orig_sql = r.get("generated_sql") or ""
        spec_dict = (
            (r.get("verification_json") or {})
            .get("checks", {})
            .get("independent_recomputation", {})
            .get("spec")
        )

        # 1. Answer mutations
        for m_type, mut_ans in (
            ("answer_plus_1pct", mutate_answer_scale(orig_ans, 1.01)),
            ("answer_plus_10pct", mutate_answer_scale(orig_ans, 1.10)),
            ("answer_digit_swap", mutate_answer_digit_swap(orig_ans)),
        ):
            if mut_ans is None:
                skipped_by_mutation[m_type] = skipped_by_mutation.get(m_type, 0) + 1
                skipped_by_category[cat] = skipped_by_category.get(cat, 0) + 1
                continue
            v_status = _verify_mutated(mut_ans, orig_rows, df, spec_dict)
            records.append(
                {
                    "question_id": qid,
                    "category": cat,
                    "run_index": run_idx,
                    "mutation_type": m_type,
                    "verification_status": v_status,
                    "crashed": False,
                    "detected": v_status == "failed",
                }
            )

        # 2. Result mutations
        for m_type, mut_rows in (
            ("result_plus_1pct", mutate_result_scale(orig_rows, 1.01)),
            ("result_plus_10pct", mutate_result_scale(orig_rows, 1.10)),
        ):
            if mut_rows is None:
                skipped_by_mutation[m_type] = skipped_by_mutation.get(m_type, 0) + 1
                skipped_by_category[cat] = skipped_by_category.get(cat, 0) + 1
                continue
            v_status = _verify_mutated(orig_ans, mut_rows, df, spec_dict)
            records.append(
                {
                    "question_id": qid,
                    "category": cat,
                    "run_index": run_idx,
                    "mutation_type": m_type,
                    "verification_status": v_status,
                    "crashed": False,
                    "detected": v_status == "failed",
                }
            )

        # 3. SQL mutations (re-execute mutated SQL, then verify)
        for m_type, mut_sql in (
            ("sql_swap_agg", mutate_sql_swap_agg(orig_sql)),
            ("sql_drop_where", mutate_sql_drop_where(orig_sql)),
            ("sql_change_filter_col", mutate_sql_change_filter_col(orig_sql, schema_cols)),
            ("sql_change_groupby_col", mutate_sql_change_groupby_col(orig_sql, schema_cols)),
        ):
            if mut_sql is None or mut_sql == orig_sql:
                skipped_by_mutation[m_type] = skipped_by_mutation.get(m_type, 0) + 1
                skipped_by_category[cat] = skipped_by_category.get(cat, 0) + 1
                continue
            try:
                exec_res = run_sql_on_dataset_bytes(
                    file_bytes=file_bytes,
                    filename=filename,
                    table_name=table_name,
                    sql=mut_sql,
                )
                v_status = _verify_mutated(orig_ans, exec_res.rows, df, spec_dict)
                crashed = False
                detected = v_status == "failed"
            except (QueryExecutionError, QueryTimeoutError):
                v_status = "crashed (not verified)"
                crashed = True
                detected = False

            records.append(
                {
                    "question_id": qid,
                    "category": cat,
                    "run_index": run_idx,
                    "mutation_type": m_type,
                    "verification_status": v_status,
                    "crashed": crashed,
                    "detected": detected,
                }
            )

    by_mutation: dict[str, dict[str, Any]] = {
        mt: {
            "mutation_type": mt,
            "total": skipped_by_mutation.get(mt, 0),
            "executed": 0,
            "crashed": 0,
            "skipped": skipped_by_mutation.get(mt, 0),
            "detected": 0,
            "detection_rate": None,
        }
        for mt in all_mutation_types
    }
    by_category: dict[str, dict[str, Any]] = {}
    for cat, sk_cnt in skipped_by_category.items():
        by_category[cat] = {
            "category": cat,
            "total": sk_cnt,
            "executed": 0,
            "crashed": 0,
            "skipped": sk_cnt,
            "detected": 0,
            "detection_rate": None,
        }

    undetected: list[dict[str, Any]] = []
    crashed_list: list[dict[str, Any]] = []

    for rec in records:
        mt = rec["mutation_type"]
        mb = by_mutation[mt]
        mb["total"] += 1

        cat = rec["category"]
        cb = by_category.setdefault(
            cat,
            {
                "category": cat,
                "total": 0,
                "executed": 0,
                "crashed": 0,
                "skipped": 0,
                "detected": 0,
                "detection_rate": None,
            },
        )
        cb["total"] += 1

        if rec["crashed"]:
            mb["crashed"] += 1
            cb["crashed"] += 1
            crashed_list.append(rec)
        else:
            mb["executed"] += 1
            cb["executed"] += 1
            if rec["detected"]:
                mb["detected"] += 1
                cb["detected"] += 1
            else:
                undetected.append(rec)

    for b in list(by_mutation.values()) + list(by_category.values()):
        b["detection_rate"] = round(b["detected"] / b["executed"], 4) if b["executed"] > 0 else None

    crashed_total = len(crashed_list)
    skipped_total = sum(skipped_by_mutation.values())
    executed_total = len(records) - crashed_total
    total = len(records) + skipped_total
    detected_total = sum(1 for r in records if not r["crashed"] and r["detected"])
    return {
        "clean_runs_tested": len(clean_runs),
        "total_mutations": total,
        "executed_total": executed_total,
        "crashed_total": crashed_total,
        "skipped_total": skipped_total,
        "detected_total": detected_total,
        "overall_detection_rate": round(detected_total / executed_total, 4) if executed_total > 0 else None,
        "by_mutation_type": sorted(by_mutation.values(), key=lambda x: x["mutation_type"]),
        "by_category": sorted(by_category.values(), key=lambda x: x["category"]),
        "undetected_mutations": undetected,
        "crashed_mutations": crashed_list,
        "records": records,
    }
