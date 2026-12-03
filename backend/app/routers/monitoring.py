from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings, get_settings
from app.llm.client import GeminiClient, LLMClient
from app.monitoring.series import compute_metric_series
from app.monitoring.service import evaluate_monitor
from app.supabase_client import get_user_supabase_client
from app.validation import parse_stored_bytes

router = APIRouter(tags=["monitoring"])


class CreateMonitorRequest(BaseModel):
    metric_id: str = Field(..., min_length=1)
    date_column: str = Field(..., min_length=1)
    granularity: Literal["day", "week", "month"]
    window_periods: int = Field(default=8, ge=2, le=100)
    z_threshold: float = Field(default=3.5, gt=0)
    min_pct_change: float = Field(default=10.0, ge=0)
    enabled: bool = True


class UpdateMonitorRequest(BaseModel):
    date_column: str | None = Field(default=None, min_length=1)
    granularity: Literal["day", "week", "month"] | None = None
    window_periods: int | None = Field(default=None, ge=2, le=100)
    z_threshold: float | None = Field(default=None, gt=0)
    min_pct_change: float | None = Field(default=None, ge=0)
    enabled: bool | None = None


class UpdateAlertStatusRequest(BaseModel):
    status: Literal["new", "read", "dismissed"]


def _get_llm_client(settings: Settings = Depends(get_settings)) -> LLMClient | None:
    if not settings.gemini_api_key:
        return None
    return GeminiClient(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.gemini_timeout_seconds,
    )


def _verify_dataset_and_schema(
    supabase: Any,
    dataset_id: str,
    user_id: str,
) -> tuple[dict[str, Any], list[str]]:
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
    schema = ver_resp.data[0].get("schema_json", []) if ver_resp.data else []
    valid_cols = [str(c.get("name")) for c in schema if c.get("name")]
    return ds_resp.data[0], valid_cols


# --- Monitors CRUD ---


@router.get("/datasets/{dataset_id}/monitors")
async def list_monitors(
    dataset_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    supabase = get_user_supabase_client(current_user.access_token, settings)
    _verify_dataset_and_schema(supabase, dataset_id, current_user.id)

    mon_resp = (
        supabase.table("monitors")
        .select("*")
        .eq("dataset_id", dataset_id)
        .eq("user_id", current_user.id)
        .order("created_at", desc=False)
        .execute()
    )
    monitors = mon_resp.data or []

    m_resp = (
        supabase.table("metric_definitions")
        .select("id, name, definition_json")
        .eq("dataset_id", dataset_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    metrics_by_id = {m["id"]: m for m in (m_resp.data or [])}

    enriched = [
        {
            **mon,
            "metric_name": metrics_by_id.get(mon["metric_id"], {}).get("name", "Metric"),
        }
        for mon in monitors
    ]
    return {"monitors": enriched}


@router.post("/datasets/{dataset_id}/monitors", status_code=status.HTTP_201_CREATED)
async def create_monitor(
    dataset_id: str,
    body: CreateMonitorRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    supabase = get_user_supabase_client(current_user.access_token, settings)
    _, valid_cols = _verify_dataset_and_schema(supabase, dataset_id, current_user.id)

    if body.date_column not in valid_cols:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Date column '{body.date_column}' does not exist in dataset schema.",
        )

    m_resp = (
        supabase.table("metric_definitions")
        .select("id, name")
        .eq("id", body.metric_id)
        .eq("dataset_id", dataset_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not m_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Saved metric definition not found for this dataset.",
        )

    try:
        ins_resp = (
            supabase.table("monitors")
            .insert(
                {
                    "user_id": current_user.id,
                    "dataset_id": dataset_id,
                    "metric_id": body.metric_id,
                    "date_column": body.date_column,
                    "granularity": body.granularity,
                    "window_periods": body.window_periods,
                    "z_threshold": body.z_threshold,
                    "min_pct_change": body.min_pct_change,
                    "enabled": body.enabled,
                }
            )
            .execute()
        )
    except Exception as exc:
        msg = str(exc)
        if "duplicate key" in msg.lower() or "23505" in msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A monitor for this metric and granularity already exists.",
            ) from exc
        raise

    if not ins_resp.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create monitor.",
        )
    return {"monitor": {**ins_resp.data[0], "metric_name": m_resp.data[0]["name"]}}


@router.patch("/datasets/{dataset_id}/monitors/{monitor_id}")
async def update_monitor(
    dataset_id: str,
    monitor_id: str,
    body: UpdateMonitorRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    supabase = get_user_supabase_client(current_user.access_token, settings)
    _, valid_cols = _verify_dataset_and_schema(supabase, dataset_id, current_user.id)

    updates: dict[str, Any] = {}
    if body.date_column is not None:
        if body.date_column not in valid_cols:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Date column '{body.date_column}' does not exist in dataset schema.",
            )
        updates["date_column"] = body.date_column
    if body.granularity is not None:
        updates["granularity"] = body.granularity
    if body.window_periods is not None:
        updates["window_periods"] = body.window_periods
    if body.z_threshold is not None:
        updates["z_threshold"] = body.z_threshold
    if body.min_pct_change is not None:
        updates["min_pct_change"] = body.min_pct_change
    if body.enabled is not None:
        updates["enabled"] = body.enabled

    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No fields provided to update.",
        )

    resp = (
        supabase.table("monitors")
        .update(updates)
        .eq("id", monitor_id)
        .eq("dataset_id", dataset_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitor not found.",
        )
    updated_mon = resp.data[0]
    m_resp = (
        supabase.table("metric_definitions")
        .select("name")
        .eq("id", updated_mon["metric_id"])
        .execute()
    )
    metric_name = m_resp.data[0]["name"] if m_resp.data else "Metric"
    return {"monitor": {**updated_mon, "metric_name": metric_name}}


@router.delete("/datasets/{dataset_id}/monitors/{monitor_id}")
async def delete_monitor(
    dataset_id: str,
    monitor_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    supabase = get_user_supabase_client(current_user.access_token, settings)
    _verify_dataset_and_schema(supabase, dataset_id, current_user.id)

    resp = (
        supabase.table("monitors")
        .delete()
        .eq("id", monitor_id)
        .eq("dataset_id", dataset_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitor not found.",
        )
    return {"deleted": True, "id": monitor_id}


@router.post("/monitors/{monitor_id}/run")
async def run_monitor_now(
    monitor_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    llm_client: LLMClient | None = Depends(_get_llm_client),
) -> dict[str, Any]:
    """Manually run a monitor on the latest dataset version and return detection detail."""
    supabase = get_user_supabase_client(current_user.access_token, settings)

    mon_resp = (
        supabase.table("monitors")
        .select("*")
        .eq("id", monitor_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not mon_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitor not found.",
        )
    monitor = mon_resp.data[0]

    ds_resp = (
        supabase.table("datasets")
        .select("*")
        .eq("id", monitor["dataset_id"])
        .eq("user_id", current_user.id)
        .execute()
    )
    ver_resp = (
        supabase.table("dataset_versions")
        .select("*")
        .eq("dataset_id", monitor["dataset_id"])
        .order("version_no", desc=True)
        .limit(1)
        .execute()
    )
    m_resp = (
        supabase.table("metric_definitions")
        .select("*")
        .eq("id", monitor["metric_id"])
        .execute()
    )
    if not ds_resp.data or not ver_resp.data or not m_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset, version, or metric definition not found.",
        )

    dataset = ds_resp.data[0]
    version = ver_resp.data[0]
    metric_row = m_resp.data[0]

    raw_bytes = supabase.storage.from_(settings.supabase_storage_bucket).download(
        version["storage_path"]
    )
    df = parse_stored_bytes(version["storage_path"], raw_bytes)

    result = evaluate_monitor(
        supabase=supabase,
        user_id=current_user.id,
        df=df,
        dataset=dataset,
        version=version,
        monitor=monitor,
        metric_row=metric_row,
        llm_client=llm_client,
    )
    return result


# --- Alerts ---


@router.get("/alerts")
async def list_alerts(
    alert_status: Literal["new", "read", "dismissed"] | None = Query(None, alias="status"),
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    supabase = get_user_supabase_client(current_user.access_token, settings)
    query = (
        supabase.table("alerts")
        .select("*")
        .eq("user_id", current_user.id)
    )
    if alert_status:
        query = query.eq("status", alert_status)

    resp = query.order("created_at", desc=True).execute()
    alerts = resp.data or []
    if not alerts:
        return {"alerts": []}

    mon_ids = list({a["monitor_id"] for a in alerts})
    mon_resp = supabase.table("monitors").select("id, dataset_id, metric_id, granularity").in_("id", mon_ids).execute()
    mons_by_id = {m["id"]: m for m in (mon_resp.data or [])}

    ds_ids = list({m["dataset_id"] for m in mons_by_id.values()})
    ds_resp = supabase.table("datasets").select("id, name").in_("id", ds_ids).execute() if ds_ids else None
    ds_by_id = {d["id"]: d["name"] for d in (ds_resp.data if ds_resp else [])}

    metric_ids = list({m["metric_id"] for m in mons_by_id.values()})
    m_resp = supabase.table("metric_definitions").select("id, name").in_("id", metric_ids).execute() if metric_ids else None
    m_by_id = {m["id"]: m["name"] for m in (m_resp.data if m_resp else [])}

    enriched = []
    for a in alerts:
        mon = mons_by_id.get(a["monitor_id"], {})
        enriched.append(
            {
                **a,
                "dataset_id": mon.get("dataset_id"),
                "dataset_name": ds_by_id.get(mon.get("dataset_id"), "Dataset"),
                "metric_name": m_by_id.get(mon.get("metric_id"), "Metric"),
                "granularity": mon.get("granularity"),
            }
        )

    return {"alerts": enriched}


@router.get("/alerts/unread-count")
async def get_unread_alert_count(
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, int]:
    supabase = get_user_supabase_client(current_user.access_token, settings)
    resp = (
        supabase.table("alerts")
        .select("id")
        .eq("user_id", current_user.id)
        .eq("status", "new")
        .execute()
    )
    return {"unread_count": len(resp.data or [])}


@router.get("/alerts/{alert_id}")
async def get_alert_detail(
    alert_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    supabase = get_user_supabase_client(current_user.access_token, settings)

    a_resp = (
        supabase.table("alerts")
        .select("*")
        .eq("id", alert_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not a_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alert not found.",
        )
    alert = a_resp.data[0]

    mon_resp = supabase.table("monitors").select("*").eq("id", alert["monitor_id"]).execute()
    monitor = mon_resp.data[0] if mon_resp.data else None

    dataset = None
    metric = None
    series_buckets: list[dict[str, Any]] = []

    if monitor:
        ds_resp = supabase.table("datasets").select("id, name").eq("id", monitor["dataset_id"]).execute()
        dataset = ds_resp.data[0] if ds_resp.data else None
        m_resp = supabase.table("metric_definitions").select("*").eq("id", monitor["metric_id"]).execute()
        metric = m_resp.data[0] if m_resp.data else None

        ver_resp = (
            supabase.table("dataset_versions")
            .select("*")
            .eq("id", alert["dataset_version_id"])
            .execute()
        )
        if ver_resp.data and metric:
            try:
                ver = ver_resp.data[0]
                raw_bytes = supabase.storage.from_(settings.supabase_storage_bucket).download(
                    ver["storage_path"]
                )
                df = parse_stored_bytes(ver["storage_path"], raw_bytes)
                def_json = metric["definition_json"]
                s_res = compute_metric_series(
                    df=df,
                    aggregation=def_json["aggregation"],
                    column=def_json.get("column"),
                    filters=def_json.get("filters") or [],
                    date_column=monitor["date_column"],
                    granularity=monitor["granularity"],
                )
                series_buckets = s_res["complete_buckets"]
            except Exception:
                series_buckets = []

    investigation_run = None
    if alert.get("investigation_run_id"):
        r_resp = (
            supabase.table("analysis_runs")
            .select("*")
            .eq("id", alert["investigation_run_id"])
            .execute()
        )
        investigation_run = r_resp.data[0] if r_resp.data else None

    return {
        "alert": alert,
        "monitor": monitor,
        "dataset": dataset,
        "metric": metric,
        "series": series_buckets,
        "investigation_run": investigation_run,
    }


@router.patch("/alerts/{alert_id}")
async def update_alert_status(
    alert_id: str,
    body: UpdateAlertStatusRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    supabase = get_user_supabase_client(current_user.access_token, settings)
    resp = (
        supabase.table("alerts")
        .update({"status": body.status})
        .eq("id", alert_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alert not found.",
        )
    return {"alert": resp.data[0]}
