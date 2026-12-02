from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings, get_settings
from app.quality.scorer import compute_quality_report
from app.supabase_client import get_user_supabase_client
from app.validation import parse_stored_bytes

router = APIRouter(prefix="/datasets", tags=["quality"])


def _get_latest_version_for_user(
    supabase: Any,
    dataset_id: str,
    user_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    ds_resp = (
        supabase.table("datasets")
        .select("*")
        .eq("id", dataset_id)
        .eq("user_id", user_id)
        .execute()
    )
    if not ds_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    ver_resp = (
        supabase.table("dataset_versions")
        .select("*")
        .eq("dataset_id", dataset_id)
        .order("version_no", desc=True)
        .limit(1)
        .execute()
    )
    if not ver_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No versions found for this dataset.",
        )

    return ds_resp.data[0], ver_resp.data[0]


def _compute_and_store_report(
    supabase: Any,
    bucket: str,
    version: dict[str, Any],
) -> dict[str, Any]:
    raw_bytes = supabase.storage.from_(bucket).download(version["storage_path"])
    df = parse_stored_bytes(version["storage_path"], raw_bytes)
    report_data = compute_quality_report(df)

    insert_resp = (
        supabase.table("quality_reports")
        .insert(
            {
                "dataset_version_id": version["id"],
                "overall_score": report_data["overall_score"],
                "metrics_json": report_data["metrics_json"],
                "issues_json": report_data["issues_json"],
                "config_json": report_data["config_json"],
            }
        )
        .execute()
    )
    if not insert_resp.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save quality report.",
        )
    return insert_resp.data[0]


@router.get("/{dataset_id}/quality")
async def get_dataset_quality(
    dataset_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return the latest quality report for the latest dataset version, computing if missing."""
    supabase = get_user_supabase_client(current_user.access_token, settings)
    dataset, latest_version = _get_latest_version_for_user(
        supabase, dataset_id, current_user.id
    )

    rep_resp = (
        supabase.table("quality_reports")
        .select("*")
        .eq("dataset_version_id", latest_version["id"])
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )

    if rep_resp.data:
        report = rep_resp.data[0]
    else:
        report = _compute_and_store_report(
            supabase, settings.supabase_storage_bucket, latest_version
        )

    return {
        "dataset": dataset,
        "version": latest_version,
        "report": report,
    }


@router.post("/{dataset_id}/quality/recompute")
async def recompute_dataset_quality(
    dataset_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Recompute and store a fresh quality report for the latest dataset version."""
    supabase = get_user_supabase_client(current_user.access_token, settings)
    dataset, latest_version = _get_latest_version_for_user(
        supabase, dataset_id, current_user.id
    )

    report = _compute_and_store_report(
        supabase, settings.supabase_storage_bucket, latest_version
    )

    return {
        "dataset": dataset,
        "version": latest_version,
        "report": report,
    }
