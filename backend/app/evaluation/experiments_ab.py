"""Experiment A (baseline accuracy & consistency) and Experiment B (verification confusion matrix)."""

from collections import defaultdict
from typing import Any

from app.evaluation.judge import judge_result
from app.verification.recompute import RecomputationError, execute_spec_with_pandas
from app.verification.spec import AnalysisSpec


def compute_experiment_a(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute baseline accuracy overall, by category, and run-to-run consistency."""
    total = len(runs)
    correct_res = sum(1 for r in runs if r.get("result_correct"))
    correct_ans = sum(1 for r in runs if r.get("answer_text_correct"))

    by_cat: dict[str, dict[str, Any]] = {}
    by_question: dict[Any, list[bool]] = defaultdict(list)
    ambiguous_runs: list[dict[str, Any]] = []

    for r in runs:
        cat = r.get("category", "unknown")
        bucket = by_cat.setdefault(
            cat, {"category": cat, "total_runs": 0, "result_correct": 0, "accuracy": 0.0}
        )
        bucket["total_runs"] += 1
        if r.get("result_correct"):
            bucket["result_correct"] += 1
        if r.get("result_ambiguous"):
            ambiguous_runs.append(
                {
                    "question_id": r["question_id"],
                    "run_index": r["run_index"],
                    "question": r["question"],
                    "judge_reason": r.get("judge_reason"),
                }
            )
        by_question[r["question_id"]].append(bool(r.get("result_correct")))

    for b in by_cat.values():
        b["accuracy"] = round(b["result_correct"] / b["total_runs"], 4) if b["total_runs"] else 0.0

    inconsistent_questions: list[dict[str, Any]] = []
    consistent_count = 0
    for qid, outcomes in by_question.items():
        if len(set(outcomes)) <= 1:
            consistent_count += 1
        else:
            inconsistent_questions.append(
                {"question_id": qid, "run_outcomes": outcomes}
            )

    return {
        "total_runs": total,
        "result_correct_count": correct_res,
        "overall_accuracy": round(correct_res / total, 4) if total else 0.0,
        "answer_text_correct_count": correct_ans,
        "answer_text_accuracy": round(correct_ans / total, 4) if total else 0.0,
        "by_category": sorted(by_cat.values(), key=lambda x: x["category"]),
        "total_questions": len(by_question),
        "consistent_questions": consistent_count,
        "inconsistent_questions_count": len(inconsistent_questions),
        "inconsistent_questions": inconsistent_questions,
        "ambiguous_runs_count": len(ambiguous_runs),
        "ambiguous_runs": ambiguous_runs,
    }


def compute_experiment_b(
    runs: list[dict[str, Any]],
    df: Any = None,
) -> dict[str, Any]:
    """Build confusion matrix of actual correctness vs verification_status and analyze disagreements."""
    statuses = ("verified", "partially_verified", "failed")
    matrix: dict[str, dict[str, int]] = {
        "wrong": {s: 0 for s in statuses},
        "correct": {s: 0 for s in statuses},
    }

    false_assurances: list[dict[str, Any]] = []
    false_alarms: list[dict[str, Any]] = []
    recompute_ran = 0
    disagreements: list[dict[str, Any]] = []

    for r in runs:
        is_correct = bool(r.get("result_correct")) and bool(r.get("answer_text_correct"))
        actual_key = "correct" if is_correct else "wrong"
        v_status = r.get("verification_status") or "failed"
        if v_status not in statuses:
            v_status = "failed"

        matrix[actual_key][v_status] += 1

        if not is_correct and v_status == "verified":
            false_assurances.append(
                {
                    "question_id": r["question_id"],
                    "run_index": r["run_index"],
                    "question": r["question"],
                    "result_correct": r.get("result_correct"),
                    "answer_text_correct": r.get("answer_text_correct"),
                    "judge_reason": r.get("judge_reason"),
                }
            )

        if is_correct and v_status == "failed":
            false_alarms.append(
                {
                    "question_id": r["question_id"],
                    "run_index": r["run_index"],
                    "question": r["question"],
                    "check_outcomes": r.get("check_outcomes"),
                }
            )

        checks = r.get("check_outcomes") or {}
        recomp_status = checks.get("independent_recomputation")
        if recomp_status in ("pass", "fail"):
            recompute_ran += 1

        if recomp_status == "fail":
            sql_right = bool(r.get("result_correct"))
            pandas_right = False
            if not sql_right and df is not None:
                spec_dict = (
                    (r.get("verification_json") or {})
                    .get("checks", {})
                    .get("independent_recomputation", {})
                    .get("spec")
                )
                if spec_dict:
                    try:
                        spec = AnalysisSpec.model_validate(spec_dict)
                        p_rows = execute_spec_with_pandas(df, spec)
                        p_ok, _, _ = judge_result(r, {"rows": p_rows})
                        pandas_right = p_ok
                    except (RecomputationError, Exception):
                        pandas_right = False

            if sql_right:
                verdict = "sql_right"
            elif pandas_right:
                verdict = "pandas_right"
            else:
                verdict = "both_wrong"

            disagreements.append(
                {
                    "question_id": r["question_id"],
                    "run_index": r["run_index"],
                    "question": r["question"],
                    "verdict": verdict,
                }
            )

    total = len(runs)
    return {
        "total_runs": total,
        "confusion_matrix": matrix,
        "false_assurances_count": len(false_assurances),
        "false_assurances": false_assurances,
        "false_alarms_count": len(false_alarms),
        "false_alarms": false_alarms,
        "recomputation_ran_count": recompute_ran,
        "recomputation_coverage": round(recompute_ran / total, 4) if total else 0.0,
        "disagreements_count": len(disagreements),
        "disagreements": disagreements,
    }
