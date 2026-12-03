import uuid
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.analyst.service import run_analysis_question
from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings, get_settings
from app.duckdb_loader import build_dataset_table_name
from app.llm.client import GeminiClient, LLMClient
from app.supabase_client import get_user_supabase_client
from app.validation import extract_preview_rows, parse_stored_bytes

router = APIRouter(prefix="/conversations", tags=["conversations"])


class CreateConversationRequest(BaseModel):
    dataset_id: str = Field(..., min_length=1)


class AskQuestionRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)


def get_llm_client(settings: Settings = Depends(get_settings)) -> LLMClient:
    return GeminiClient(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.gemini_timeout_seconds,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: CreateConversationRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Start a conversation on the latest version of a user's dataset."""
    supabase = get_user_supabase_client(current_user.access_token, settings)

    ds_resp = (
        supabase.table("datasets")
        .select("id, name")
        .eq("id", body.dataset_id)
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
        .select("*")
        .eq("dataset_id", body.dataset_id)
        .order("version_no", desc=True)
        .limit(1)
        .execute()
    )
    if not ver_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No versions found for this dataset.",
        )
    latest_version = ver_resp.data[0]

    conv_resp = (
        supabase.table("conversations")
        .insert(
            {
                "user_id": current_user.id,
                "dataset_version_id": latest_version["id"],
            }
        )
        .execute()
    )
    if not conv_resp.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create conversation.",
        )

    # Compute max date per date-like column so Investigate panel can default to last full month
    date_bounds: dict[str, str] = {}
    try:
        raw_bytes = supabase.storage.from_(settings.supabase_storage_bucket).download(
            latest_version["storage_path"]
        )
        df = parse_stored_bytes(latest_version["storage_path"], raw_bytes)
        for col_info in latest_version.get("schema_json") or []:
            cname = col_info.get("name")
            itype = str(col_info.get("dtype", ""))
            if not cname or cname not in df.columns:
                continue
            if "date" in cname.lower() or "time" in cname.lower() or "datetime" in itype:
                parsed = pd.to_datetime(df[cname], errors="coerce", format="mixed").dropna()
                if len(parsed) > 0:
                    date_bounds[cname] = parsed.max().strftime("%Y-%m-%d")
    except Exception:
        date_bounds = {}

    return {
        "conversation": conv_resp.data[0],
        "dataset": ds_resp.data[0],
        "version": latest_version,
        "date_bounds": date_bounds,
    }


@router.get("/{conversation_id}/runs")
async def list_conversation_runs(
    conversation_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """List all analysis runs in a conversation owned by the current user."""
    supabase = get_user_supabase_client(current_user.access_token, settings)

    conv_resp = (
        supabase.table("conversations")
        .select("*")
        .eq("id", conversation_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not conv_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    runs_resp = (
        supabase.table("analysis_runs")
        .select("*")
        .eq("conversation_id", conversation_id)
        .order("created_at", desc=False)
        .execute()
    )

    return {
        "conversation": conv_resp.data[0],
        "runs": runs_resp.data or [],
    }


@router.post("/{conversation_id}/ask")
async def ask_question(
    conversation_id: str,
    body: AskQuestionRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    llm_client: LLMClient = Depends(get_llm_client),
) -> dict[str, Any]:
    """Ask a natural-language question on the conversation's dataset version."""
    question = body.question.strip()
    if not question:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question cannot be empty.",
        )

    supabase = get_user_supabase_client(current_user.access_token, settings)

    conv_resp = (
        supabase.table("conversations")
        .select("*")
        .eq("id", conversation_id)
        .eq("user_id", current_user.id)
        .execute()
    )
    if not conv_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    conversation = conv_resp.data[0]

    ver_resp = (
        supabase.table("dataset_versions")
        .select("*")
        .eq("id", conversation["dataset_version_id"])
        .execute()
    )
    if not ver_resp.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset version not found.",
        )
    version = ver_resp.data[0]

    ds_resp = (
        supabase.table("datasets")
        .select("id, name")
        .eq("id", version["dataset_id"])
        .execute()
    )
    dataset_name = ds_resp.data[0]["name"] if ds_resp.data else "dataset"

    # Fetch latest quality issues for uncertainty caveats (if present)
    quality_issues: list[dict[str, Any]] = []
    try:
        q_resp = (
            supabase.table("quality_reports")
            .select("issues_json")
            .eq("dataset_version_id", version["id"])
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if q_resp.data:
            quality_issues = q_resp.data[0].get("issues_json") or []
    except Exception:
        quality_issues = []

    # Fetch saved metric definitions for this dataset (if any)
    metric_definitions: list[dict[str, Any]] = []
    try:
        m_resp = (
            supabase.table("metric_definitions")
            .select("*")
            .eq("dataset_id", version["dataset_id"])
            .eq("user_id", current_user.id)
            .execute()
        )
        metric_definitions = m_resp.data or []
    except Exception:
        metric_definitions = []

    # Fetch last 4 turns for follow-up context
    hist_resp = (
        supabase.table("analysis_runs")
        .select("question, generated_sql, answer_text, error")
        .eq("conversation_id", conversation_id)
        .order("created_at", desc=False)
        .execute()
    )
    history_turns = [r for r in (hist_resp.data or []) if not r.get("error")][-4:]

    raw_bytes = supabase.storage.from_(settings.supabase_storage_bucket).download(
        version["storage_path"]
    )
    df = parse_stored_bytes(version["storage_path"], raw_bytes)
    sample_rows = extract_preview_rows(df, limit=5)

    table_name = build_dataset_table_name(
        current_user.id,
        version["dataset_id"],
        version["version_no"],
    )
    run_id = str(uuid.uuid4())

    outcome = run_analysis_question(
        llm_client=llm_client,
        file_bytes=raw_bytes,
        filename=version["storage_path"],
        table_name=table_name,
        schema_json=version["schema_json"],
        sample_rows=sample_rows,
        question=question,
        history_turns=history_turns,
        run_id=run_id,
        dataset_name=dataset_name,
        version_no=version["version_no"],
        quality_issues=quality_issues,
        fault_injection=settings.datamind_fault_injection,
        original_df=df,
        metric_definitions=metric_definitions,
    )

    run_insert = (
        supabase.table("analysis_runs")
        .insert(
            {
                "id": outcome["id"],
                "conversation_id": conversation_id,
                "question": outcome["question"],
                "generated_sql": outcome["generated_sql"],
                "result_json": outcome["result_json"],
                "answer_text": outcome["answer_text"],
                "verification_status": outcome["verification_status"],
                "verification_json": outcome["verification_json"],
                "evidence_json": outcome["evidence_json"],
                "error": outcome["error"],
                "duration_ms": outcome["duration_ms"],
            }
        )
        .execute()
    )
    if not run_insert.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save analysis run.",
        )

    return {"run": run_insert.data[0]}
