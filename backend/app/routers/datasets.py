from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field

from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings, get_settings
from app.monitoring.service import evaluate_monitors_for_version_bg
from app.quality.scorer import compute_quality_report
from app.supabase_client import get_user_supabase_client
from app.validation import (
    extract_preview_rows,
    parse_and_validate_upload,
    parse_stored_bytes,
    sanitize_filename,
)

router = APIRouter(prefix="/datasets", tags=["datasets"])


class RenameDatasetRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)


async def _read_upload_with_limit(file: UploadFile, max_bytes: int) -> bytes:
    """Read an uploaded file in chunks, aborting early if it exceeds max_bytes."""
    chunks: list[bytes] = []
    total = 0
    chunk_size = 1024 * 1024  # 1 MB

    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            max_mb = max_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds the maximum allowed size of {max_mb} MB.",
            )
        chunks.append(chunk)

    return b"".join(chunks)


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    dataset_id: Optional[str] = Form(None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Upload a CSV or XLSX file to create a new dataset (v1) or a new immutable version."""
    filename = file.filename or ""
    raw_bytes = await _read_upload_with_limit(file, settings.max_upload_bytes)
    parsed = parse_and_validate_upload(filename, raw_bytes, settings.max_upload_bytes)

    supabase = get_user_supabase_client(current_user.access_token, settings)
    created_new_dataset = False

    if dataset_id:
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
                detail="Dataset not found or you do not have access to it.",
            )
        dataset_row = ds_resp.data[0]
        target_dataset_id = dataset_row["id"]

        ver_resp = (
            supabase.table("dataset_versions")
            .select("version_no")
            .eq("dataset_id", target_dataset_id)
            .order("version_no", desc=True)
            .limit(1)
            .execute()
        )
        latest_ver = ver_resp.data[0]["version_no"] if ver_resp.data else 0
        version_no = latest_ver + 1
    else:
        dataset_name = (name or "").strip() or Path(filename).stem or "Untitled Dataset"
        insert_ds = (
            supabase.table("datasets")
            .insert({"user_id": current_user.id, "name": dataset_name})
            .execute()
        )
        if not insert_ds.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create dataset record.",
            )
        dataset_row = insert_ds.data[0]
        target_dataset_id = dataset_row["id"]
        version_no = 1
        created_new_dataset = True

    safe_name = sanitize_filename(filename)
    storage_path = f"{current_user.id}/{target_dataset_id}/{version_no}/{safe_name}"
    content_type = (
        "text/csv"
        if parsed.extension == ".csv"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    try:
        supabase.storage.from_(settings.supabase_storage_bucket).upload(
            path=storage_path,
            file=raw_bytes,
            file_options={"content-type": content_type, "upsert": "false"},
        )
    except Exception as exc:
        if created_new_dataset:
            supabase.table("datasets").delete().eq("id", target_dataset_id).execute()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to upload file to storage: {exc}",
        ) from exc

    try:
        ver_insert = (
            supabase.table("dataset_versions")
            .insert(
                {
                    "dataset_id": target_dataset_id,
                    "version_no": version_no,
                    "storage_path": storage_path,
                    "row_count": parsed.row_count,
                    "column_count": parsed.column_count,
                    "schema_json": parsed.schema_json,
                }
            )
            .execute()
        )
        if not ver_insert.data:
            raise RuntimeError("Empty response when inserting dataset_versions row.")
        version_row = ver_insert.data[0]
    except Exception as exc:
        # Roll back uploaded storage object and newly created dataset row
        try:
            supabase.storage.from_(settings.supabase_storage_bucket).remove([storage_path])
        except Exception:
            pass
        if created_new_dataset:
            try:
                supabase.table("datasets").delete().eq("id", target_dataset_id).execute()
            except Exception:
                pass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save dataset version metadata: {exc}",
        ) from exc

    # Automatically compute and store the Phase 2 quality report on upload
    report_data = compute_quality_report(parsed.dataframe.copy())
    supabase.table("quality_reports").insert(
        {
            "dataset_version_id": version_row["id"],
            "overall_score": report_data["overall_score"],
            "metrics_json": report_data["metrics_json"],
            "issues_json": report_data["issues_json"],
            "config_json": report_data["config_json"],
        }
    ).execute()

    # Phase 6: evaluate enabled monitors asynchronously after upload & quality report
    background_tasks.add_task(
        evaluate_monitors_for_version_bg,
        current_user.access_token,
        current_user.id,
        settings,
        target_dataset_id,
        version_row["id"],
    )

    return {
        "dataset": dataset_row,
        "version": version_row,
    }


@router.get("")
async def list_datasets(
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """List all datasets owned by the authenticated user with their latest version."""
    supabase = get_user_supabase_client(current_user.access_token, settings)

    ds_resp = (
        supabase.table("datasets")
        .select("*")
        .eq("user_id", current_user.id)
        .order("created_at", desc=True)
        .execute()
    )
    datasets = ds_resp.data or []
    if not datasets:
        return {"datasets": []}

    dataset_ids = [d["id"] for d in datasets]
    ver_resp = (
        supabase.table("dataset_versions")
        .select("*")
        .in_("dataset_id", dataset_ids)
        .order("version_no", desc=True)
        .execute()
    )
    versions = ver_resp.data or []

    versions_by_dataset: dict[str, list[dict[str, Any]]] = {}
    for v in versions:
        versions_by_dataset.setdefault(v["dataset_id"], []).append(v)

    enriched = []
    for ds in datasets:
        ds_versions = versions_by_dataset.get(ds["id"], [])
        latest = ds_versions[0] if ds_versions else None
        enriched.append(
            {
                **ds,
                "version_count": len(ds_versions),
                "latest_version": latest,
            }
        )

    return {"datasets": enriched}


@router.get("/{dataset_id}")
async def get_dataset_detail(
    dataset_id: str,
    version_no: Optional[int] = Query(None, ge=1),
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return dataset metadata, version list, and a 100-row preview for the selected version."""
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
        .select("*")
        .eq("dataset_id", dataset_id)
        .order("version_no", desc=True)
        .execute()
    )
    versions = ver_resp.data or []
    if not versions:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No versions found for this dataset.",
        )

    if version_no is not None:
        selected = next((v for v in versions if v["version_no"] == version_no), None)
        if selected is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Version {version_no} not found for this dataset.",
            )
    else:
        selected = versions[0]

    try:
        raw_bytes = supabase.storage.from_(settings.supabase_storage_bucket).download(
            selected["storage_path"]
        )
        df = parse_stored_bytes(selected["storage_path"], raw_bytes)
        preview_rows = extract_preview_rows(df, limit=100)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to load dataset preview: {exc}",
        ) from exc

    return {
        "dataset": dataset,
        "versions": versions,
        "selected_version": selected,
        "preview_rows": preview_rows,
    }


@router.patch("/{dataset_id}")
async def rename_dataset(
    dataset_id: str,
    body: RenameDatasetRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Rename a dataset owned by the authenticated user."""
    cleaned_name = body.name.strip()
    if not cleaned_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dataset name cannot be empty.",
        )

    supabase = get_user_supabase_client(current_user.access_token, settings)
    resp = (
        supabase.table("datasets")
        .update({"name": cleaned_name})
        .eq("id", dataset_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    return {"dataset": resp.data[0]}


@router.delete("/{dataset_id}")
async def delete_dataset(
    dataset_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Delete a dataset, all of its version metadata, and its stored files."""
    supabase = get_user_supabase_client(current_user.access_token, settings)

    ds_resp = (
        supabase.table("datasets")
        .select("id")
        .eq("id", dataset_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not ds_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    ver_resp = (
        supabase.table("dataset_versions")
        .select("storage_path")
        .eq("dataset_id", dataset_id)
        .execute()
    )
    storage_paths = [v["storage_path"] for v in (ver_resp.data or []) if v.get("storage_path")]

    if storage_paths:
        try:
            supabase.storage.from_(settings.supabase_storage_bucket).remove(storage_paths)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to delete stored dataset files: {exc}",
            ) from exc

    supabase.table("datasets").delete().eq("id", dataset_id).eq("user_id", current_user.id).execute()

    return {"deleted": True, "id": dataset_id}
