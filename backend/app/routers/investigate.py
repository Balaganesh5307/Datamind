import time
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings, get_settings
from app.llm.client import GeminiClient, LLMClient
from app.rootcause.contribution import compute_contribution_analysis
from app.rootcause.narrate import STANDING_NOTE, narrate_contribution_analysis
from app.supabase_client import get_user_supabase_client
from app.validation import parse_stored_bytes

router = APIRouter(prefix="/datasets/{dataset_id}", tags=["investigate"])


class InvestigateRequest(BaseModel):
    metric_name: str | None = None
    aggregation: Literal["sum", "count", "count_distinct", "avg", "min", "max"] | None = None
    column: str | None = None
    date_column: str = Field(..., min_length=1)
    current_start: str = Field(..., min_length=1)
    current_end: str = Field(..., min_length=1)
    previous_start: str = Field(..., min_length=1)
    previous_end: str = Field(..., min_length=1)
    conversation_id: str | None = None


def get_llm_client(settings: Settings = Depends(get_settings)) -> LLMClient:
    return GeminiClient(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.gemini_timeout_seconds,
    )


@router.post("/investigate")
async def investigate_change(
    dataset_id: str,
    body: InvestigateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    llm_client: LLMClient = Depends(get_llm_client),
) -> dict[str, Any]:
    """Run deterministic root-cause contribution analysis and store as an analysis_run."""
    start_t = time.perf_counter()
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
        .limit(1)
        .execute()
    )
    if not ver_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No versions found for this dataset.",
        )
    version = ver_resp.data[0]

    # Resolve metric definition or ad-hoc aggregation+column
    metric_filters: list[dict[str, Any]] = []
    if body.metric_name:
        m_resp = (
            supabase.table("metric_definitions")
            .select("*")
            .eq("dataset_id", dataset_id)
            .eq("user_id", current_user.id)
            .eq("name", body.metric_name)
            .execute()
        )
        if not m_resp.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Metric '{body.metric_name}' not found.",
            )
        m_row = m_resp.data[0]
        def_json = m_row["definition_json"]
        metric_name = m_row["name"]
        aggregation = def_json["aggregation"]
        column = def_json.get("column")
        metric_filters = def_json.get("filters") or []
    else:
        if not body.aggregation:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide either metric_name or aggregation.",
            )
        aggregation = body.aggregation
        column = body.column
        metric_name = f"{aggregation}({column or '*'})"

    if aggregation not in ("sum", "count"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Root-cause investigation supports sum and count metrics only; this metric uses {aggregation}.",
        )

    raw_bytes = supabase.storage.from_(settings.supabase_storage_bucket).download(
        version["storage_path"]
    )
    df = parse_stored_bytes(version["storage_path"], raw_bytes)

    try:
        analysis = compute_contribution_analysis(
            df=df,
            metric_name=metric_name,
            aggregation=aggregation,
            column=column,
            filters=metric_filters,
            date_column=body.date_column,
            current_start=body.current_start,
            current_end=body.current_end,
            previous_start=body.previous_start,
            previous_end=body.previous_end,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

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
                    else "Per-dimension deltas did not sum to total delta (or total delta is undefined)."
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
        "columns_used": [body.date_column] + ([column] if column else []) + analysis["dimensions_considered"],
        "aggregate_operations": [f"{aggregation}({column or '*'})"],
        "filters": [
            f"{f['column']} {f['op']} {f['value']!r}" for f in metric_filters
        ],
        "group_by": analysis["dimensions_considered"][:3],
        "date_range": [
            f"{body.current_start}..{body.current_end} vs {body.previous_start}..{body.previous_end}"
        ],
        "formula_description": (
            f"Deterministic contribution breakdown of {metric_name} on {body.date_column}: "
            f"({body.current_start} to {body.current_end}) vs ({body.previous_start} to {body.previous_end})."
        ),
    }

    # Format top dimension's top 10 values for table & ECharts bar chart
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

    # Ensure we have a conversation_id to attach the analysis_run to
    conversation_id = body.conversation_id
    if not conversation_id:
        conv_resp = (
            supabase.table("conversations")
            .insert(
                {
                    "user_id": current_user.id,
                    "dataset_version_id": version["id"],
                }
            )
            .execute()
        )
        if not conv_resp.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create conversation for investigation.",
            )
        conversation_id = conv_resp.data[0]["id"]

    auto_question = (
        f"Investigate change in {metric_name} "
        f"({body.current_start}..{body.current_end} vs {body.previous_start}..{body.previous_end})"
    )
    duration_ms = int((time.perf_counter() - start_t) * 1000)

    run_insert = (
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
    if not run_insert.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save investigation run.",
        )

    return {"run": run_insert.data[0]}
