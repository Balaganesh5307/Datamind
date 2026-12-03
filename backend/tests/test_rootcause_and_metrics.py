"""Unit tests for Phase 5 metric definitions and deterministic root-cause analysis.

Hand-computed fixture for test_contribution_hand_computed_fixture:
Previous period (2026-01-01 to 2026-01-31):
  - North, Tech:   100
  - North, Office:  50
  - South, Tech:   200
  - West,  Office:  50  (Cancelled -> excluded when metric filters status != 'Cancelled')
  Total previous (non-Cancelled) = 350 (3 rows)

Current period (2026-02-01 to 2026-02-28):
  - North, Tech:   120  (delta = +20)
  - North, Office:  50  (delta = 0)
  - South, Tech:    50  (delta = -150)
  - East,  Office:  30  (delta = +30, current_only)
  Total current (non-Cancelled) = 250 (4 rows)

Expected headline:
  - previous_value = 350.0, current_value = 250.0
  - total_delta = -100.0, pct_change = -100/350 * 100 = -28.5714%
  - row_count: 3 -> 4 (delta +1, "grew")
  - region deltas: South=-150 (share 1.5), East=+30 (share -0.3), North=+20 (share -0.2); sum = -100.0
  - category deltas: Tech=-130 (share 1.3), Office=+30 (share -0.3); sum = -100.0
  - region explains |-150| = 150 of -100 drop vs category |-130| = 130 -> region ranks #1!
"""

import pandas as pd
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings, get_settings
from app.llm.client import FakeLLMClient
from app.main import app
from app.metrics import MetricDefinitionJson, validate_metric_columns_against_schema
from app.rootcause.contribution import compute_contribution_analysis
from app.rootcause.narrate import STANDING_NOTE, narrate_contribution_analysis
from app.verification.recompute import run_independent_recomputation
from app.verification.spec import AnalysisSpec


def _sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"order_date": "2026-01-05", "region": "North", "category": "Tech", "status": "Complete", "amount": 100.0},
            {"order_date": "2026-01-10", "region": "North", "category": "Office", "status": "Complete", "amount": 50.0},
            {"order_date": "2026-01-15", "region": "South", "category": "Tech", "status": "Complete", "amount": 200.0},
            {"order_date": "2026-01-20", "region": "West", "category": "Office", "status": "Cancelled", "amount": 50.0},
            {"order_date": "2026-02-05", "region": "North", "category": "Tech", "status": "Complete", "amount": 120.0},
            {"order_date": "2026-02-10", "region": "North", "category": "Office", "status": "Complete", "amount": 50.0},
            {"order_date": "2026-02-15", "region": "South", "category": "Tech", "status": "Complete", "amount": 50.0},
            {"order_date": "2026-02-20", "region": "East", "category": "Office", "status": "Complete", "amount": 30.0},
        ]
    )


def test_contribution_hand_computed_fixture():
    df = _sample_df()
    res = compute_contribution_analysis(
        df=df,
        metric_name="Revenue",
        aggregation="sum",
        column="amount",
        filters=[{"column": "status", "op": "neq", "value": "Cancelled"}],
        date_column="order_date",
        current_start="2026-02-01",
        current_end="2026-02-28",
        previous_start="2026-01-01",
        previous_end="2026-01-31",
    )

    h = res["headline"]
    assert h["previous_value"] == 350.0
    assert h["current_value"] == 250.0
    assert h["total_delta"] == -100.0
    assert h["pct_change"] == pytest.approx(-28.5714, abs=1e-3)
    assert h["previous_row_count"] == 3
    assert h["current_row_count"] == 4
    assert h["filtered_row_set_direction"] == "grew"
    assert res["invariant_passed"] is True

    # Region should rank #1 because South (-150) explains more of the drop than Tech (-130)
    assert res["dimensions"][0]["dimension"] == "region"
    region_vals = {v["value"]: v for v in res["dimensions"][0]["values"]}
    assert region_vals["South"]["delta"] == -150.0
    assert region_vals["East"]["delta"] == 30.0
    assert region_vals["East"]["presence"] == "current_only"
    assert region_vals["North"]["delta"] == 20.0


@pytest.mark.parametrize("agg", ["avg", "min", "max", "count_distinct"])
def test_investigate_endpoint_rejects_non_additive_metrics(monkeypatch, agg: str):
    class FakeQuery:
        def __init__(self, table_name: str):
            self.table_name = table_name

        def select(self, *args, **kwargs):
            return self

        def eq(self, *args, **kwargs):
            return self

        def order(self, *args, **kwargs):
            return self

        def limit(self, *args, **kwargs):
            return self

        def execute(self):
            class Resp:
                def __init__(self, data):
                    self.data = data

            if self.table_name == "datasets":
                return Resp([{"id": "ds-1", "name": "Sales", "user_id": "user-1"}])
            if self.table_name == "dataset_versions":
                return Resp([{"id": "ver-1", "dataset_id": "ds-1", "version_no": 1, "storage_path": "u/d/1/s.csv"}])
            return Resp([])

    class FakeSupabase:
        def table(self, name: str):
            return FakeQuery(name)

    monkeypatch.setattr("app.routers.investigate.get_user_supabase_client", lambda token, s: FakeSupabase())
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(id="user-1", email="u@example.com", access_token="tok")
    app.dependency_overrides[get_settings] = lambda: Settings(supabase_url="https://example.supabase.co", supabase_anon_key="anon")
    try:
        client = TestClient(app)
        resp = client.post(
            "/datasets/ds-1/investigate",
            json={
                "aggregation": agg,
                "column": "amount",
                "date_column": "order_date",
                "current_start": "2026-02-01",
                "current_end": "2026-02-28",
                "previous_start": "2026-01-01",
                "previous_end": "2026-01-31",
            },
        )
        assert resp.status_code == 400
        assert (
            resp.json()["detail"]
            == f"Root-cause investigation supports sum and count metrics only; this metric uses {agg}."
        )
    finally:
        app.dependency_overrides.clear()


def test_contribution_previous_zero_empty_period_and_null_dimension():
    df = pd.DataFrame(
        [
            {"order_date": "2026-02-05", "region": None, "amount": 80.0},
            {"order_date": "2026-02-10", "region": "North", "amount": 20.0},
        ]
    )
    res = compute_contribution_analysis(
        df=df,
        metric_name="sum(amount)",
        aggregation="sum",
        column="amount",
        filters=[],
        date_column="order_date",
        current_start="2026-02-01",
        current_end="2026-02-28",
        previous_start="2026-01-01",
        previous_end="2026-01-31",
    )
    assert res["headline"]["previous_value"] == 0.0
    assert res["headline"]["current_value"] == 100.0
    assert res["headline"]["pct_change"] is None
    assert any("0" in n for n in res["edge_case_notes"])
    dim_vals = {v["value"]: v for v in res["dimensions"][0]["values"]}
    assert "(NULL)" in dim_vals
    assert dim_vals["(NULL)"]["current"] == 80.0
    assert dim_vals["(NULL)"]["presence"] == "current_only"


def test_narration_and_number_check():
    df = _sample_df()
    analysis = compute_contribution_analysis(
        df=df,
        metric_name="Revenue",
        aggregation="sum",
        column="amount",
        filters=[{"column": "status", "op": "neq", "value": "Cancelled"}],
        date_column="order_date",
        current_start="2026-02-01",
        current_end="2026-02-28",
        previous_start="2026-01-01",
        previous_end="2026-01-31",
    )

    ok_llm = FakeLLMClient(
        responses=[
            f"Revenue changed by -100.0 (from 350.0 to 250.0). South had a delta of -150.0. {STANDING_NOTE}"
        ]
    )
    text_ok, chk_ok = narrate_contribution_analysis(ok_llm, analysis)
    assert STANDING_NOTE in text_ok
    assert chk_ok["status"] == "pass"

    bad_llm = FakeLLMClient(
        responses=[f"Revenue dropped by 999999. {STANDING_NOTE}"]
    )
    _, chk_bad = narrate_contribution_analysis(bad_llm, analysis)
    assert chk_bad["status"] == "fail"


def test_definition_aware_recompute_applies_stored_metric_filters():
    df = _sample_df()
    metric_defs = [
        {
            "name": "Revenue",
            "description": "Sum of amount excluding Cancelled",
            "definition_json": {
                "aggregation": "sum",
                "column": "amount",
                "filters": [{"column": "status", "op": "neq", "value": "Cancelled"}],
                "date_column": "order_date",
            },
        }
    ]
    # Even if LLM spec omits the neq filter, recompute applies it deterministically
    spec = AnalysisSpec(supported=True, metric_name="Revenue", operation="sum", column="amount")
    # Total non-cancelled amount in _sample_df = 350 + 250 = 600
    res = run_independent_recomputation(
        df=df,
        spec=spec,
        duckdb_rows=[{"revenue": 600.0}],
        metric_definitions=metric_defs,
    )
    assert res["status"] == "pass"
    assert res["metric_used"]["name"] == "Revenue"


def test_metric_validation_rejects_unknown_columns():
    schema = [{"name": "amount", "dtype": "float64"}, {"name": "status", "dtype": "object"}]
    bad_col = MetricDefinitionJson(aggregation="sum", column="missing_col")
    with pytest.raises(HTTPException) as exc1:
        validate_metric_columns_against_schema(bad_col, schema)
    assert exc1.value.status_code == 400

    bad_filter = MetricDefinitionJson(
        aggregation="sum",
        column="amount",
        filters=[{"column": "unknown_col", "op": "neq", "value": "x"}],
    )
    with pytest.raises(HTTPException) as exc2:
        validate_metric_columns_against_schema(bad_filter, schema)
    assert exc2.value.status_code == 400
