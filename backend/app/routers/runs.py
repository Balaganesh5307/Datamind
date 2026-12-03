from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings, get_settings
from app.supabase_client import get_user_supabase_client

router = APIRouter(tags=["runs"])


@router.get("/runs/{run_id}")
async def get_run_detail(
    run_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return a single stored analysis run with evidence and verification (read-only, never recomputed)."""
    supabase = get_user_supabase_client(current_user.access_token, settings)

    run_resp = (
        supabase.table("analysis_runs")
        .select("*")
        .eq("id", run_id)
        .execute()
    )
    if not run_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Analysis run not found.",
        )
    run = run_resp.data[0]

    conv_resp = (
        supabase.table("conversations")
        .select("*")
        .eq("id", run["conversation_id"])
        .eq("user_id", current_user.id)
        .execute()
    )
    if not conv_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Analysis run not found.",
        )
    conversation = conv_resp.data[0]

    ver_resp = (
        supabase.table("dataset_versions")
        .select("id, dataset_id, version_no, created_at")
        .eq("id", conversation["dataset_version_id"])
        .execute()
    )
    version = ver_resp.data[0] if ver_resp.data else None

    dataset = None
    if version:
        ds_resp = (
            supabase.table("datasets")
            .select("id, name")
            .eq("id", version["dataset_id"])
            .execute()
        )
        dataset = ds_resp.data[0] if ds_resp.data else None

    return {
        "run": run,
        "conversation": conversation,
        "dataset": dataset,
        "version": version,
    }


@router.get("/datasets/{dataset_id}/runs")
async def list_dataset_runs(
    dataset_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return all analysis runs for a dataset (newest first) for Audit History."""
    supabase = get_user_supabase_client(current_user.access_token, settings)

    ds_resp = (
        supabase.table("datasets")
        .select("*")
        .eq("id", dataset_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not ds_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )
    dataset = ds_resp.data[0]

    ver_resp = (
        supabase.table("dataset_versions")
        .select("id, version_no")
        .eq("dataset_id", dataset_id)
        .execute()
    )
    versions = ver_resp.data or []
    if not versions:
        return {"dataset": dataset, "runs": []}

    version_ids = [v["id"] for v in versions]
    conv_resp = (
        supabase.table("conversations")
        .select("id, dataset_version_id")
        .eq("user_id", current_user.id)
        .in_("dataset_version_id", version_ids)
        .execute()
    )
    convs = conv_resp.data or []
    if not convs:
        return {"dataset": dataset, "runs": []}

    conv_ids = [c["id"] for c in convs]
    runs_resp = (
        supabase.table("analysis_runs")
        .select("*")
        .in_("conversation_id", conv_ids)
        .order("created_at", desc=True)
        .execute()
    )

    return {
        "dataset": dataset,
        "runs": runs_resp.data or [],
    }
