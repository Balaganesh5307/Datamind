"""Unit tests for the Phase 1-6 evaluation harness."""

import json
import subprocess
import sys
from pathlib import Path
import pytest

from app.evaluation.experiment_c import (
    mutate_answer_digit_swap,
    mutate_answer_scale,
    mutate_result_scale,
    mutate_sql_change_filter_col,
    mutate_sql_change_groupby_col,
    mutate_sql_drop_where,
    mutate_sql_swap_agg,
)
from app.evaluation.experiments_ab import compute_experiment_a, compute_experiment_b
from app.evaluation.judge import judge_answer_text, judge_result
from app.evaluation.loader import load_questions


# --- Loader ---


def test_loader_rejects_null_expected_values(tmp_path: Path):
    q_file = tmp_path / "q.json"
    q_file.write_text(
        json.dumps([{"id": 1, "category": "total", "question": "Total?", "expected": None}]),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="null expected values"):
        load_questions(q_file)


def test_loader_accepts_scalar_and_rows(tmp_path: Path):
    q_file = tmp_path / "q.json"
    q_file.write_text(
        json.dumps(
            [
                {"id": 1, "category": "total", "question": "Total?", "expected": 100},
                {"id": 2, "category": "group_by", "question": "By reg?", "expected": [{"r": "N", "v": 10}]},
            ]
        ),
        encoding="utf-8",
    )
    items = load_questions(q_file)
    assert items[0]["expected_type"] == "scalar"
    assert items[1]["expected_type"] == "rows"


# --- Correctness Judge ---


def test_judge_scalar_equal_within_and_outside_tolerance():
    q = {"expected_type": "scalar", "expected_value": 1000.0, "expected_rows": None, "category": "total"}
    ok_eq, _ = judge_result(q, {"rows": [{"total": 1000.0}]})
    assert ok_eq is True

    # 0.4% off -> within 0.5% tolerance
    ok_within, _ = judge_result(q, {"rows": [{"total": 1004.0}]})
    assert ok_within is True

    # 1.0% off -> outside 0.5% tolerance
    ok_out, _ = judge_result(q, {"rows": [{"total": 1010.0}]})
    assert ok_out is False


def test_judge_groupby_set_equality_and_top_n_order():
    q_gb = {
        "expected_type": "rows",
        "expected_value": None,
        "expected_rows": [{"region": "North", "sales": 100}, {"region": "South", "sales": 200}],
        "category": "group_by",
    }
    ok_gb, _ = judge_result(
        q_gb,
        {"rows": [{"region": "South", "s": 200}, {"region": "North", "s": 100}]},
    )
    assert ok_gb is True

    q_top = {**q_gb, "category": "top_n"}
    ok_top_wrong_order, _ = judge_result(
        q_top,
        {"rows": [{"region": "South", "s": 200}, {"region": "North", "s": 100}]},
    )
    assert ok_top_wrong_order is False

    ok_top_right_order, _ = judge_result(
        q_top,
        {"rows": [{"region": "North", "s": 100}, {"region": "South", "s": 200}]},
    )
    assert ok_top_right_order is True

    ans_ok, _ = judge_answer_text(
        {"expected_type": "scalar", "expected_value": 350.0, "expected_rows": None},
        "Total sales is 350.",
    )
    assert ans_ok is True


# --- Experiment A & B Confusion Matrix ---


def test_experiment_a_and_b_confusion_matrix():
    runs = [
        # Correct & verified
        {
            "question_id": 1,
            "category": "total",
            "question": "Q1",
            "run_index": 0,
            "result_correct": True,
            "answer_text_correct": True,
            "verification_status": "verified",
            "check_outcomes": {"independent_recomputation": "pass"},
            "judge_reason": "ok",
        },
        # Wrong & verified -> FALSE ASSURANCE
        {
            "question_id": 1,
            "category": "total",
            "question": "Q1",
            "run_index": 1,
            "result_correct": False,
            "answer_text_correct": False,
            "verification_status": "verified",
            "check_outcomes": {"independent_recomputation": "pass"},
            "judge_reason": "mismatch",
        },
        # Correct & failed -> FALSE ALARM
        {
            "question_id": 2,
            "category": "filter",
            "question": "Q2",
            "run_index": 0,
            "result_correct": True,
            "answer_text_correct": True,
            "verification_status": "failed",
            "check_outcomes": {"independent_recomputation": "fail"},
            "judge_reason": "ok",
        },
        # Wrong & partially_verified
        {
            "question_id": 3,
            "category": "unsupported",
            "question": "Q3",
            "run_index": 0,
            "result_correct": False,
            "answer_text_correct": True,
            "verification_status": "partially_verified",
            "check_outcomes": {"independent_recomputation": "unsupported"},
            "judge_reason": "mismatch",
        },
    ]

    exp_a = compute_experiment_a(runs)
    assert exp_a["total_runs"] == 4
    assert exp_a["result_correct_count"] == 2
    assert exp_a["inconsistent_questions_count"] == 1  # Q1 had True and False

    exp_b = compute_experiment_b(runs)
    cm = exp_b["confusion_matrix"]
    total_cm = sum(cm["wrong"].values()) + sum(cm["correct"].values())
    assert total_cm == 4
    assert cm["correct"]["verified"] == 1
    assert cm["correct"]["failed"] == 1
    assert cm["wrong"]["verified"] == 1
    assert cm["wrong"]["partially_verified"] == 1
    assert exp_b["false_assurances_count"] == 1
    assert exp_b["false_alarms_count"] == 1
    assert exp_b["recomputation_coverage"] == 0.75
    assert exp_b["disagreements"][0]["verdict"] == "sql_right"


# --- Mutation Functions ---


def test_mutation_functions_modify_exact_targets():
    assert mutate_answer_scale("Total is 100.00.", 1.01) == "Total is 101.00."
    assert mutate_answer_scale("Total is 100.00.", 1.10) == "Total is 110.00."
    assert mutate_answer_digit_swap("Total is 1234.") == "Total is 2134."

    mut_rows = mutate_result_scale([{"region": "North", "sales": 100.0}], 1.10)
    assert mut_rows == [{"region": "North", "sales": 110.0}]

    sql = "SELECT region, SUM(sales) FROM t WHERE category = 'Tech' GROUP BY region"
    assert "AVG" in (mutate_sql_swap_agg(sql) or "").upper()
    assert "WHERE" not in (mutate_sql_drop_where(sql) or "").upper()
    assert "region" in (mutate_sql_change_filter_col(sql, ["region", "category", "sales"]) or "")
    gb_mut = mutate_sql_change_groupby_col(sql, ["region", "category", "sales"]) or ""
    assert "GROUP BY category" in gb_mut


# --- Dry-run Determinism ---


def test_dry_run_produces_identical_outputs(tmp_path: Path):
    out1 = tmp_path / "run1"
    out2 = tmp_path / "run2"
    backend_dir = Path(__file__).resolve().parents[1]

    for out in (out1, out2):
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.evaluation.run",
                "--dry-run",
                "--runs",
                "2",
                "--experiment",
                "all",
                "--out-dir",
                str(out),
            ],
            cwd=str(backend_dir),
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stderr

    for fname in ("results.md", "experiment_a.csv", "experiment_b.csv", "experiment_c.csv"):
        assert (out1 / fname).read_text(encoding="utf-8") == (out2 / fname).read_text(encoding="utf-8")
