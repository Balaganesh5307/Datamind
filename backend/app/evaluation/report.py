"""Deterministic report writer for evaluation results (JSON, CSV, and results.md)."""

import csv
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any


def get_git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL, text=True
        )
        return out.strip()
    except Exception:
        return "unknown"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_evaluation_reports(
    out_dir: Path,
    metadata: dict[str, Any],
    runs: list[dict[str, Any]],
    exp_a: dict[str, Any] | None = None,
    exp_b: dict[str, Any] | None = None,
    exp_c: dict[str, Any] | None = None,
) -> Path:
    """Write raw JSON, CSV tables for A/B/C, and code-generated results.md."""
    out_dir.mkdir(parents=True, exist_ok=True)

    (out_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, default=str), encoding="utf-8"
    )
    (out_dir / "raw_runs.json").write_text(
        json.dumps(runs, indent=2, default=str), encoding="utf-8"
    )

    md_lines: list[str] = [
        "# Evaluation Results",
        "",
        "## Run Configuration",
        f"- Model: `{metadata.get('model_name')}`",
        f"- Temperature: `{metadata.get('temperature')}`",
        f"- Runs per question (N): `{metadata.get('runs_per_question')}`",
        f"- Dataset SHA-256: `{metadata.get('dataset_sha256')}`",
        f"- Git commit: `{metadata.get('git_commit')}`",
        f"- Dry run: `{metadata.get('dry_run')}`",
        f"- Total runs: `{len(runs)}`",
        "",
    ]

    if exp_a is not None:
        (out_dir / "experiment_a.json").write_text(
            json.dumps(exp_a, indent=2, default=str), encoding="utf-8"
        )
        with (out_dir / "experiment_a.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f, fieldnames=["category", "total_runs", "result_correct", "accuracy"]
            )
            writer.writeheader()
            writer.writerows(exp_a["by_category"])

        md_lines.extend(
            [
                "## Experiment A: Baseline Accuracy & Consistency",
                f"- Overall result accuracy: `{exp_a['result_correct_count']}/{exp_a['total_runs']}` (`{exp_a['overall_accuracy']:.4f}`)",
                f"- Overall answer-text accuracy: `{exp_a['answer_text_correct_count']}/{exp_a['total_runs']}` (`{exp_a['answer_text_accuracy']:.4f}`)",
                f"- Run-to-run consistent questions: `{exp_a['consistent_questions']}/{exp_a['total_questions']}`",
                f"- Inconsistent questions: `{exp_a['inconsistent_questions_count']}`",
                f"- Ambiguous multi-column runs: `{exp_a.get('ambiguous_runs_count', 0)}`",
                "",
                "| Category | Total Runs | Result Correct | Accuracy |",
                "| --- | ---: | ---: | ---: |",
            ]
        )
        for row in exp_a["by_category"]:
            md_lines.append(
                f"| {row['category']} | {row['total_runs']} | {row['result_correct']} | {row['accuracy']:.4f} |"
            )
        md_lines.append("")

        if exp_a.get("ambiguous_runs"):
            md_lines.append("### Ambiguous Runs (Missing `expected_column`)")
            for ar in exp_a["ambiguous_runs"]:
                md_lines.append(
                    f"- Q{ar['question_id']} (run {ar['run_index']}): {ar['question']} — {ar['judge_reason']}"
                )
            md_lines.append("")

    if exp_b is not None:
        (out_dir / "experiment_b.json").write_text(
            json.dumps(exp_b, indent=2, default=str), encoding="utf-8"
        )
        cm = exp_b["confusion_matrix"]
        with (out_dir / "experiment_b.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f, fieldnames=["actual", "verified", "partially_verified", "failed"]
            )
            writer.writeheader()
            for actual_key in ("wrong", "correct"):
                writer.writerow({"actual": actual_key, **cm[actual_key]})

        md_lines.extend(
            [
                "## Experiment B: Verification Confusion Matrix",
                f"- Total runs: `{exp_b['total_runs']}`",
                f"- Recomputation coverage: `{exp_b['recomputation_ran_count']}/{exp_b['total_runs']}` (`{exp_b['recomputation_coverage']:.4f}`)",
                f"- False assurances (wrong & verified): `{exp_b['false_assurances_count']}`",
                f"- False alarms (correct & failed): `{exp_b['false_alarms_count']}`",
                f"- SQL vs Pandas disagreements: `{exp_b['disagreements_count']}`",
                "",
                "| Actual | verified | partially_verified | failed |",
                "| --- | ---: | ---: | ---: |",
                f"| wrong | {cm['wrong']['verified']} | {cm['wrong']['partially_verified']} | {cm['wrong']['failed']} |",
                f"| correct | {cm['correct']['verified']} | {cm['correct']['partially_verified']} | {cm['correct']['failed']} |",
                "",
            ]
        )
        if exp_b["false_assurances"]:
            md_lines.append("### False Assurances")
            for fa in exp_b["false_assurances"]:
                md_lines.append(
                    f"- Q{fa['question_id']} (run {fa['run_index']}): {fa['question']} — {fa['judge_reason']}"
                )
            md_lines.append("")

        if exp_b["disagreements"]:
            md_lines.append("### SQL vs Pandas Disagreements")
            for d in exp_b["disagreements"]:
                md_lines.append(
                    f"- Q{d['question_id']} (run {d['run_index']}): verdict=`{d['verdict']}`"
                )
            md_lines.append("")

    if exp_c is not None:
        def _fmt_rate(val: float | None) -> str:
            return "N/A" if val is None else f"{val:.4f}"

        (out_dir / "experiment_c.json").write_text(
            json.dumps(exp_c, indent=2, default=str), encoding="utf-8"
        )
        with (out_dir / "experiment_c.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "mutation_type",
                    "total",
                    "executed",
                    "crashed",
                    "skipped",
                    "detected",
                    "detection_rate",
                ],
            )
            writer.writeheader()
            for row in exp_c["by_mutation_type"]:
                writer.writerow(
                    {
                        **row,
                        "detection_rate": _fmt_rate(row["detection_rate"]),
                    }
                )

        md_lines.extend(
            [
                "## Experiment C: Controlled Fault Injection",
                f"- Clean runs tested: `{exp_c['clean_runs_tested']}`",
                f"- Total mutations: `{exp_c['total_mutations']}`",
                f"- Executed: `{exp_c['executed_total']}` | Crashed (not verified): `{exp_c['crashed_total']}` | Skipped: `{exp_c.get('skipped_total', 0)}`",
                f"- Detected (over executed): `{exp_c['detected_total']}/{exp_c['executed_total']}` (`{_fmt_rate(exp_c['overall_detection_rate'])}`)",
                f"- Undetected count: `{len(exp_c['undetected_mutations'])}`",
                "",
                "| Mutation Type | Total | Executed | Crashed (not verified) | Skipped | Detected | Detection Rate |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in exp_c["by_mutation_type"]:
            md_lines.append(
                f"| {row['mutation_type']} | {row['total']} | {row['executed']} | {row['crashed']} | {row.get('skipped', 0)} | {row['detected']} | {_fmt_rate(row['detection_rate'])} |"
            )
        md_lines.append("")

        md_lines.extend(
            [
                "| Category | Total | Executed | Crashed (not verified) | Skipped | Detected | Detection Rate |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in exp_c["by_category"]:
            md_lines.append(
                f"| {row['category']} | {row['total']} | {row['executed']} | {row['crashed']} | {row.get('skipped', 0)} | {row['detected']} | {_fmt_rate(row['detection_rate'])} |"
            )
        md_lines.append("")

        if exp_c.get("crashed_mutations"):
            md_lines.append("### Crashed Mutations (Not Verified)")
            for c in exp_c["crashed_mutations"]:
                md_lines.append(
                    f"- Q{c['question_id']} ({c['category']}, run {c['run_index']}): `{c['mutation_type']}` -> `{c['verification_status']}`"
                )
            md_lines.append("")

        if exp_c["undetected_mutations"]:
            md_lines.append("### Undetected Mutations")
            for u in exp_c["undetected_mutations"]:
                md_lines.append(
                    f"- Q{u['question_id']} ({u['category']}, run {u['run_index']}): `{u['mutation_type']}` -> `{u['verification_status']}`"
                )
            md_lines.append("")

    (out_dir / "results.md").write_text("\n".join(md_lines), encoding="utf-8")
    return out_dir
