"""LLM narration of deterministic contribution tables + Phase 4 number check."""

import json
from typing import Any

from app.llm.client import LLMClient, LLMError
from app.verification.numbers import check_numbers_in_answer

STANDING_NOTE = "This shows what the data contains, not proven causes."


def _build_narration_payload(analysis: dict[str, Any]) -> dict[str, Any]:
    """Slice analysis down to headline + top 3 dimensions (top 5 values each)."""
    top_dims = []
    for d in (analysis.get("dimensions") or [])[:3]:
        top_dims.append(
            {
                "dimension": d["dimension"],
                "explained_top3_share": d["explained_top3_share"],
                "top_values": d["values"][:5],
            }
        )
    return {
        "metric": analysis["metric"],
        "periods": analysis["periods"],
        "headline": analysis["headline"],
        "edge_case_notes": analysis.get("edge_case_notes", []),
        "top_dimensions": top_dims,
    }


def _collect_table_rows_for_number_check(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten all computed numbers into row dicts so Phase 4 check_numbers_in_answer can verify them."""
    rows: list[dict[str, Any]] = []
    headline = payload.get("headline") or {}
    rows.append(
        {
            "current_value": headline.get("current_value"),
            "previous_value": headline.get("previous_value"),
            "total_delta": headline.get("total_delta"),
            "pct_change": headline.get("pct_change"),
            "current_row_count": headline.get("current_row_count"),
            "previous_row_count": headline.get("previous_row_count"),
            "row_count_delta": headline.get("row_count_delta"),
        }
    )
    for dim in payload.get("top_dimensions") or []:
        if dim.get("explained_top3_share") is not None:
            rows.append({"explained_share_pct": round(dim["explained_top3_share"] * 100.0, 4)})
        for val in dim.get("top_values") or []:
            share_pct = (
                round(val["share_of_total_delta"] * 100.0, 4)
                if val.get("share_of_total_delta") is not None
                else None
            )
            rows.append(
                {
                    "current": val.get("current"),
                    "previous": val.get("previous"),
                    "delta": val.get("delta"),
                    "share_pct": share_pct,
                }
            )
    return rows


def narrate_contribution_analysis(
    llm_client: LLMClient,
    analysis: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Generate a non-causal summary from computed tables and run Phase 4 number check."""
    payload = _build_narration_payload(analysis)

    system_prompt = (
        "You summarize a deterministic period-over-period contribution breakdown.\n"
        "Strict rules:\n"
        "1. Use ONLY numbers explicitly present in the JSON tables below. Never invent or estimate numbers.\n"
        "2. Describe which segments/dimensions had the largest positive or negative deltas (contributing factors).\n"
        "3. NEVER claim causation. Do NOT use causal words such as 'because', 'due to', 'caused by', 'led to', or 'as a result of'.\n"
        "4. Mention if the filtered row count grew or shrank, and mention any edge_case_notes if present.\n"
        f"5. End your response with the exact sentence: \"{STANDING_NOTE}\""
    )

    user_msg = f"Computed contribution tables (JSON):\n{json.dumps(payload, default=str)}"

    try:
        narration = llm_client.generate(
            system_prompt,
            [{"role": "user", "content": user_msg}],
        ).strip()
    except LLMError as exc:
        h = analysis["headline"]
        narration = (
            f"Metric {analysis['metric']['name']} changed by {h.get('total_delta')} "
            f"(from {h.get('previous_value')} to {h.get('current_value')}). "
            f"Narration LLM unavailable ({exc}). {STANDING_NOTE}"
        )

    if STANDING_NOTE not in narration:
        narration = f"{narration}\n\n{STANDING_NOTE}"

    check_rows = _collect_table_rows_for_number_check(payload)
    number_check = check_numbers_in_answer(narration, check_rows)
    return narration, number_check
