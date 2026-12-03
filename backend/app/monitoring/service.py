"""Monitor evaluation service: series -> detection -> idempotent alert + investigation."""

import logging
import time
import uuid
from typing import Any

import pandas as pd

from app.config import Settings
from app.llm.client import GeminiClient, LLMClient
from app.monitoring.detect import detect_anomaly
from app.monitoring.series import compute_metric_series
from app.rootcause.contribution import compute_contribution_analysis
from app.rootcause.narrate import STANDING_NOTE, narrate_contribution_analysis
from app.supabase_client import get_user_supabase_client
from app.validation import parse_stored_bytes

logger = logging.getLogger(__name__)


def build_alert_message(
    metric_name: str,
    granularity: str,
    detection: dict[str, Any],
) -> str:
    """Build a deterministic alert message from computed numbers only (no LLM)."""
    latest = detection["latest_period"]
    observed = detection["observed"]
    expected = detection["expected"]
    pct_change = detection["pct_change"]
    robust_z = detection["robust_z"]
    direction = detection["direction"] or "changed"

    period_label = f"{latest['period_start']} to {latest['period_end']}"
    if detection.get("expected_is_zero"):
        change_str = "expected baseline is 0 (percentage change undefined)"
    else:
        change_str = f"{pct_change:+.2f}% vs expected {expected:,.2f}"

    if detection.get("mad_zero_fallback"):
        z_str = "MAD is 0 (evaluated against min_pct_change only)"
    else:
        z_str = f"robust Z = {robust_z:.2f}"

    return (
        f"{metric_name} ({granularity}: {period_label}) moved {direction} to "
        f"{observed:,.2f} ({change_str}; {z_str})."
    )


def _run_linked_investigation(
    supabase: Any,
    user_id: str,
    dataset: dict[str, Any],
    version: dict[str, Any],
    df: pd.DataFrame,
    metric_row: dict[str, Any],
    monitor: dict[str, Any],
    detection: dict[str, Any],
    llm_client: LLMClient | None,
) -> str | None:
    """Run Phase 5 contribution analysis + narration and store in analysis_runs."""
    latest = detection["latest_period"]
    prev = detection["previous_period"]
    if not latest or not prev or llm_client is None:
        return None

    start_t = time.perf_counter()
    def_json = metric_row["definition_json"]
    metric_name = metric_row["name"]
    aggregation = def_json["aggregation"]
    column = def_json.get("column")
    metric_filters = def_json.get("filters") or []
    date_column = monitor["date_column"]

    analysis = compute_contribution_analysis(
        df=df,
        metric_name=metric_name,
        aggregation=aggregation,
        column=column,
        filters=metric_filters,
        date_column=date_column,
        current_start=latest["period_start"],
        current_end=latest["period_end"],
        previous_start=prev["period_start"],
        previous_end=prev["period_end"],
    )

    narration, number_check = narrate_contribution_analysis(llm_client, analysis)
    invariant_ok = bool(analysis.get("invariant_passed"))
    numbers_ok = number_check.get("status") == "pass"
    verification_status = "verified" if (invariant_ok and numbers_ok) else "failed"

    verification_json = {
        "status": verification_status,
        "checks": {
            "contribution_invariant": {
                "status": "pass" if invariant_ok else "fail",
                "details": (
                    "Per-dimension deltas sum to total delta within tolerance."
                    if invariant_ok
                    else "Per-dimension deltas did not sum to total delta."
                ),
            },
            "number_check": number_check,
        },
        "uncertainty_notes": [
            f"Computed on dataset version v{version['version_no']}.",
            *analysis.get("edge_case_notes", []),
            STANDING_NOTE,
        ],
    }

    run_id = str(uuid.uuid4())
    evidence_json = {
        "execution_id": run_id,
        "dataset_name": dataset["name"],
        "dataset_version": version["version_no"],
        "metric_used": analysis["metric"],
        "periods": analysis["periods"],
        "dimensions_considered": analysis["dimensions_considered"],
        "columns_used": [date_column]
        + ([column] if column else [])
        + analysis["dimensions_considered"],
        "aggregate_operations": [f"{aggregation}({column or '*'})"],
        "filters": [f"{f['column']} {f['op']} {f['value']!r}" for f in metric_filters],
        "group_by": analysis["dimensions_considered"][:3],
        "date_range": [
            f"{latest['period_start']}..{latest['period_end']} vs {prev['period_start']}..{prev['period_end']}"
        ],
        "formula_description": (
            f"Monitor-triggered contribution breakdown of {metric_name} on {date_column}: "
            f"({latest['period_start']} to {latest['period_end']}) vs "
            f"({prev['period_start']} to {prev['period_end']})."
        ),
    }

    top_dim = analysis["dimensions"][0] if analysis["dimensions"] else None
    table_rows: list[dict[str, Any]] = []
    if top_dim:
        for v in top_dim["values"][:10]:
            share_pct = (
                round(v["share_of_total_delta"] * 100.0, 2)
                if v.get("share_of_total_delta") is not None
                else None
            )
            table_rows.append(
                {
                    "Value": v["value"],
                    "Previous": v["previous"],
                    "Current": v["current"],
                    "Delta": v["delta"],
                    "Share %": share_pct,
                }
            )

    result_json = {
        "columns": ["Value", "Previous", "Current", "Delta", "Share %"] if table_rows else [],
        "rows": table_rows,
        "row_count": len(table_rows),
        "truncated": False,
        "chart": (
            {"type": "bar", "x_key": "Value", "y_key": "Delta"}
            if table_rows
            else {"type": "none"}
        ),
        "investigation": analysis,
    }

    conv_resp = (
        supabase.table("conversations")
        .insert({"user_id": user_id, "dataset_version_id": version["id"]})
        .execute()
    )
    if not conv_resp.data:
        return None
    conversation_id = conv_resp.data[0]["id"]

    auto_question = (
        f"Monitor alert investigation for {metric_name} "
        f"({latest['period_start']}..{latest['period_end']} vs {prev['period_start']}..{prev['period_end']})"
    )
    duration_ms = int((time.perf_counter() - start_t) * 1000)

    run_resp = (
        supabase.table("analysis_runs")
        .insert(
            {
                "id": run_id,
                "conversation_id": conversation_id,
                "question": auto_question,
                "generated_sql": None,
                "result_json": result_json,
                "answer_text": narration,
                "verification_status": verification_status,
                "verification_json": verification_json,
                "evidence_json": evidence_json,
                "error": None,
                "duration_ms": duration_ms,
            }
        )
        .execute()
    )
    return run_resp.data[0]["id"] if run_resp.data else None


def evaluate_monitor(
    supabase: Any,
    user_id: str,
    df: pd.DataFrame,
    dataset: dict[str, Any],
    version: dict[str, Any],
    monitor: dict[str, Any],
    metric_row: dict[str, Any],
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """Evaluate a single monitor against a dataset version and create an idempotent alert if triggered."""
    def_json = metric_row["definition_json"]
    series_res = compute_metric_series(
        df=df,
        aggregation=def_json["aggregation"],
        column=def_json.get("column"),
        filters=def_json.get("filters") or [],
        date_column=monitor["date_column"],
        granularity=monitor["granularity"],
    )

    detection = detect_anomaly(
        complete_buckets=series_res["complete_buckets"],
        window_periods=int(monitor["window_periods"]),
        z_threshold=float(monitor["z_threshold"]),
        min_pct_change=float(monitor["min_pct_change"]),
        partial_skipped=series_res["partial_skipped"],
    )

    if not detection["alert"]:
        return {"detection": detection, "alert": None}

    # Idempotency check: one alert per (monitor_id, dataset_version_id)
    existing_resp = (
        supabase.table("alerts")
        .select("*")
        .eq("monitor_id", monitor["id"])
        .eq("dataset_version_id", version["id"])
        .execute()
    )
    if existing_resp.data:
        return {"detection": detection, "alert": existing_resp.data[0], "idempotent": True}

    investigation_run_id: str | None = None
    agg = def_json.get("aggregation", "")
    non_additive_note = ""
    if agg not in ("sum", "count"):
        non_additive_note = (
            f" Root-cause investigation is not available for {agg} metrics."
        )
    else:
        try:
            investigation_run_id = _run_linked_investigation(
                supabase=supabase,
                user_id=user_id,
                dataset=dataset,
                version=version,
                df=df,
                metric_row=metric_row,
                monitor=monitor,
                detection=detection,
                llm_client=llm_client,
            )
        except Exception as exc:
            # Investigation failure must never lose the alert
            logger.warning("Linked investigation failed for monitor %s: %s", monitor["id"], exc)

    latest = detection["latest_period"]
    message = build_alert_message(metric_row["name"], monitor["granularity"], detection)
    if non_additive_note:
        message = f"{message}{non_additive_note}"

    alert_payload = {
        "monitor_id": monitor["id"],
        "user_id": user_id,
        "dataset_version_id": version["id"],
        "period_start": latest["period_start"],
        "period_end": latest["period_end"],
        "observed": detection["observed"],
        "expected": detection["expected"],
        "pct_change": detection["pct_change"],
        "robust_z": detection["robust_z"],
        "direction": detection["direction"],
        "message": message,
        "status": "new",
        "investigation_run_id": investigation_run_id,
    }

    try:
        ins_resp = supabase.table("alerts").insert(alert_payload).execute()
        alert_row = ins_resp.data[0] if ins_resp.data else None
    except Exception:
        # Handle race condition on unique(monitor_id, dataset_version_id)
        retry_resp = (
            supabase.table("alerts")
            .select("*")
            .eq("monitor_id", monitor["id"])
            .eq("dataset_version_id", version["id"])
            .execute()
        )
        alert_row = retry_resp.data[0] if retry_resp.data else None

    return {"detection": detection, "alert": alert_row}


def evaluate_monitors_for_version_bg(
    access_token: str,
    user_id: str,
    settings: Settings,
    dataset_id: str,
    version_id: str,
) -> None:
    """FastAPI BackgroundTask: evaluate all enabled monitors after a new version upload."""
    try:
        supabase = get_user_supabase_client(access_token, settings)

        mon_resp = (
            supabase.table("monitors")
            .select("*")
            .eq("dataset_id", dataset_id)
            .eq("user_id", user_id)
            .eq("enabled", True)
            .execute()
        )
        monitors = mon_resp.data or []
        if not monitors:
            return

        ds_resp = supabase.table("datasets").select("*").eq("id", dataset_id).execute()
        ver_resp = supabase.table("dataset_versions").select("*").eq("id", version_id).execute()
        if not ds_resp.data or not ver_resp.data:
            return
        dataset = ds_resp.data[0]
        version = ver_resp.data[0]

        raw_bytes = supabase.storage.from_(settings.supabase_storage_bucket).download(
            version["storage_path"]
        )
        df = parse_stored_bytes(version["storage_path"], raw_bytes)

        llm_client: LLMClient | None = None
        if settings.gemini_api_key:
            llm_client = GeminiClient(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                timeout_seconds=settings.gemini_timeout_seconds,
            )

        metric_ids = list({m["metric_id"] for m in monitors})
        m_resp = (
            supabase.table("metric_definitions")
            .select("*")
            .in_("id", metric_ids)
            .execute()
        )
        metrics_by_id = {m["id"]: m for m in (m_resp.data or [])}

        for mon in monitors:
            metric_row = metrics_by_id.get(mon["metric_id"])
            if not metric_row:
                continue
            evaluate_monitor(
                supabase=supabase,
                user_id=user_id,
                df=df,
                dataset=dataset,
                version=version,
                monitor=mon,
                metric_row=metric_row,
                llm_client=llm_client,
            )
    except Exception as exc:
        logger.exception("Background monitor evaluation failed for dataset %s: %s", dataset_id, exc)
