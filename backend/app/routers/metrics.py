from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings, get_settings
from app.metrics import MetricDefinitionJson, validate_metric_columns_against_schema
from app.supabase_client import get_user_supabase_client

router = APIRouter(prefix="/datasets/{dataset_id}/metrics", tags=["metrics"])


class CreateMetricRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    definition_json: MetricDefinitionJson


class UpdateMetricRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    definition_json: MetricDefinitionJson | None = None


def _get_dataset_and_latest_schema(
    supabase: Any,
    dataset_id: str,
    user_id: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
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
        .select("schema_json")
        .eq("dataset_id", dataset_id)
        .order("version_no", desc=True)
        .limit(1)
        .execute()
    )
    schema_json = ver_resp.data[0].get("schema_json", []) if ver_resp.data else []
    return ds_resp.data[0], schema_json


@router.get("")
async def list_metrics(
    dataset_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    supabase = get_user_supabase_client(current_user.access_token, settings)
    _get_dataset_and_latest_schema(supabase, dataset_id, current_user.id)

    resp = (
        supabase.table("metric_definitions")
        .select("*")
        .eq("dataset_id", dataset_id)
        .eq("user_id", current_user.id)
        .order("created_at", desc=False)
        .execute()
    )
    return {"metrics": resp.data or []}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_metric(
    dataset_id: str,
    body: CreateMetricRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    supabase = get_user_supabase_client(current_user.access_token, settings)
    _, schema_json = _get_dataset_and_latest_schema(
        supabase, dataset_id, current_user.id
    )
    validate_metric_columns_against_schema(body.definition_json, schema_json)

    cleaned_name = body.name.strip()
    if not cleaned_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Metric name cannot be empty.",
        )

    try:
        resp = (
            supabase.table("metric_definitions")
            .insert(
                {
                    "user_id": current_user.id,
                    "dataset_id": dataset_id,
                    "name": cleaned_name,
                    "description": body.description.strip(),
                    "definition_json": body.definition_json.model_dump(),
                }
            )
            .execute()
        )
    except Exception as exc:
        msg = str(exc)
        if "duplicate key" in msg.lower() or "23505" in msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A metric named '{cleaned_name}' already exists for this dataset.",
            ) from exc
        raise

    if not resp.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create metric definition.",
        )
    return {"metric": resp.data[0]}


@router.patch("/{metric_id}")
async def update_metric(
    dataset_id: str,
    metric_id: str,
    body: UpdateMetricRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    supabase = get_user_supabase_client(current_user.access_token, settings)
    _, schema_json = _get_dataset_and_latest_schema(
        supabase, dataset_id, current_user.id
    )

    updates: dict[str, Any] = {
        "updated_at": datetime.now(timezone.utc).isoformat()
    }
    if body.name is not None:
        cleaned = body.name.strip()
        if not cleaned:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Metric name cannot be empty.",
            )
        updates["name"] = cleaned
    if body.description is not None:
        updates["description"] = body.description.strip()
    if body.definition_json is not None:
        validate_metric_columns_against_schema(body.definition_json, schema_json)
        updates["definition_json"] = body.definition_json.model_dump()

    try:
        resp = (
            supabase.table("metric_definitions")
            .update(updates)
            .eq("id", metric_id)
            .eq("dataset_id", dataset_id)
            .eq("user_id", current_user.id)
            .execute()
        )
    except Exception as exc:
        msg = str(exc)
        if "duplicate key" in msg.lower() or "23505" in msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A metric with that name already exists for this dataset.",
            ) from exc
        raise

    if not resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Metric definition not found.",
        )
    return {"metric": resp.data[0]}


@router.delete("/{metric_id}")
async def delete_metric(
    dataset_id: str,
    metric_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    supabase = get_user_supabase_client(current_user.access_token, settings)
    _get_dataset_and_latest_schema(supabase, dataset_id, current_user.id)

    resp = (
        supabase.table("metric_definitions")
        .delete()
        .eq("id", metric_id)
        .eq("dataset_id", dataset_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Metric definition not found.",
        )
    return {"deleted": True, "id": metric_id}
