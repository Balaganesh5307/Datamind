"""Unit tests for Phase 6 monitoring series, robust-Z detector, idempotency, and service.

Hand-computed fixtures:
- Trailing window (8 periods): [100, 102, 98, 101, 99, 103, 97, 100]
  Sorted: [97, 98, 99, 100, 100, 101, 102, 103] -> median = 100.0
  Deviations from 100: [0, 2, 2, 1, 1, 3, 3, 0] -> sorted [0, 0, 1, 1, 2, 2, 3, 3] -> MAD = 1.5
  - Spike observed = 200.0 -> robust_z = 0.6745 * (200 - 100) / 1.5 = 44.9667, pct_change = +100.0%
  - Drop observed = 10.0   -> robust_z = 0.6745 * (10 - 100) / 1.5 = -40.47, pct_change = -90.0%
  - Normal observed = 102.0 -> robust_z = 0.6745 * 2 / 1.5 = 0.8993 (< 3.5), pct_change = +2.0% (< 10%)
"""

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings, get_settings
from app.llm.client import FakeLLMClient, LLMError
from app.main import app
from app.monitoring.detect import detect_anomaly
from app.monitoring.series import compute_metric_series
from app.monitoring.service import build_alert_message, evaluate_monitor
from app.rootcause.narrate import STANDING_NOTE


def _make_buckets(values: list[float]) -> list[dict]:
    return [
        {
            "period_start": f"2025-{i + 1:02d}-01",
            "period_end": f"2025-{i + 1:02d}-28",
            "value": v,
            "row_count": 10,
            "is_partial": False,
        }
        for i, v in enumerate(values)
    ]


BASE_8 = [100.0, 102.0, 98.0, 101.0, 99.0, 103.0, 97.0, 100.0]


def test_detect_clear_spike():
    res = detect_anomaly(_make_buckets(BASE_8 + [200.0]), window_periods=8, z_threshold=3.5, min_pct_change=10.0)
    assert res["status"] == "alert"
    assert res["alert"] is True
    assert res["direction"] == "up"
    assert res["expected"] == 100.0
    assert res["observed"] == 200.0
    assert res["robust_z"] == pytest.approx(44.9667, abs=1e-3)
    assert res["pct_change"] == 100.0


def test_detect_clear_drop():
    res = detect_anomaly(_make_buckets(BASE_8 + [10.0]), window_periods=8, z_threshold=3.5, min_pct_change=10.0)
    assert res["status"] == "alert"
    assert res["alert"] is True
    assert res["direction"] == "down"
    assert res["robust_z"] == pytest.approx(-40.47, abs=1e-2)
    assert res["pct_change"] == -90.0


def test_detect_normal_series_no_alert():
    res = detect_anomaly(_make_buckets(BASE_8 + [102.0]), window_periods=8, z_threshold=3.5, min_pct_change=10.0)
    assert res["status"] == "normal"
    assert res["alert"] is False
    assert res["direction"] is None


def test_detect_mad_zero_fallback():
    flat = [100.0] * 8
    alert_res = detect_anomaly(_make_buckets(flat + [150.0]), window_periods=8, z_threshold=3.5, min_pct_change=10.0)
    assert alert_res["mad"] == 0.0
    assert alert_res["mad_zero_fallback"] is True
    assert alert_res["robust_z"] is None
    assert alert_res["alert"] is True
    msg = build_alert_message("Revenue", "month", alert_res)
    assert "MAD is 0" in msg

    normal_res = detect_anomaly(_make_buckets(flat + [105.0]), window_periods=8, z_threshold=3.5, min_pct_change=10.0)
    assert normal_res["mad_zero_fallback"] is True
    assert normal_res["alert"] is False


def test_detect_insufficient_history():
    res = detect_anomaly(_make_buckets([100.0, 105.0, 110.0]), window_periods=8)
    assert res["status"] == "insufficient_history"
    assert res["alert"] is False


def test_detect_expected_zero():
    # Median = 0.0, MAD = 0.5
    zero_med = [0.0, 1.0, -1.0, 0.0, 1.0, -1.0, 0.0, 0.0]
    res = detect_anomaly(_make_buckets(zero_med + [10.0]), window_periods=8, z_threshold=3.5, min_pct_change=10.0)
    assert res["expected"] == 0.0
    assert res["expected_is_zero"] is True
    assert res["pct_change"] is None
    assert res["alert"] is True
    msg = build_alert_message("Revenue", "month", res)
    assert "percentage change undefined" in msg


def test_partial_last_month_is_skipped():
    # 9 complete months (Jan..Sep 2025) + 1 partial month (Oct 15, 2025) with a huge spike
    rows = []
    for m in range(1, 10):
        rows.append({"order_date": f"2025-{m:02d}-01", "region": "North", "amount": 50.0})
        rows.append({"order_date": f"2025-{m:02d}-28", "region": "South", "amount": 50.0})
    # Partial October ending on Oct 15 with huge spike 9999
    rows.append({"order_date": "2025-10-15", "region": "North", "amount": 9999.0})

    df = pd.DataFrame(rows)
    series_res = compute_metric_series(
        df=df,
        aggregation="sum",
        column="amount",
        filters=[],
        date_column="order_date",
        granularity="month",
    )
    assert series_res["partial_skipped"] is not None
    assert series_res["partial_skipped"]["period_start"] == "2025-10-01"
    assert len(series_res["complete_buckets"]) == 9

    det = detect_anomaly(
        series_res["complete_buckets"],
        window_periods=8,
        partial_skipped=series_res["partial_skipped"],
    )
    assert det["status"] == "normal"
    assert det["alert"] is False
    assert det["observed"] == 100.0


# --- Idempotency & Service Investigation Link Tests ---


class _FakeQuery:
    def __init__(self, store: dict, table_name: str):
        self.store = store
        self.table_name = table_name
        self._filters: list[tuple[str, object]] = []
        self._insert_data = None

    def select(self, *args, **kwargs):
        return self

    def eq(self, col: str, val):
        self._filters.append((col, val))
        return self

    def insert(self, data: dict):
        self._insert_data = dict(data)
        return self

    def execute(self):
        class Resp:
            def __init__(self, data):
                self.data = data

        rows = self.store.setdefault(self.table_name, [])
        if self._insert_data is not None:
            row = {"id": f"{self.table_name}-{len(rows) + 1}", **self._insert_data}
            if self.table_name == "alerts":
                for existing in rows:
                    if (
                        existing["monitor_id"] == row["monitor_id"]
                        and existing["dataset_version_id"] == row["dataset_version_id"]
                    ):
                        raise RuntimeError("duplicate key value violates unique constraint (23505)")
            rows.append(row)
            return Resp([row])

        matched = [
            r for r in rows if all(r.get(k) == v for k, v in self._filters)
        ]
        return Resp(matched)


class _FakeSupabase:
    def __init__(self):
        self.store: dict[str, list[dict]] = {"alerts": [], "conversations": [], "analysis_runs": []}

    def table(self, name: str):
        return _FakeQuery(self.store, name)


def test_service_creates_idempotent_alert_with_linked_investigation():
    rows = []
    for m in range(1, 9):
        rows.append({"order_date": f"2025-{m:02d}-01", "region": "North", "amount": 50.0})
        rows.append({"order_date": f"2025-{m:02d}-28", "region": "South", "amount": 50.0})
    # Month 9 complete (Sep 1..Sep 30) with spike: North 250, South 50 -> total 300
    rows.append({"order_date": "2025-09-01", "region": "North", "amount": 250.0})
    rows.append({"order_date": "2025-09-30", "region": "South", "amount": 50.0})
    df = pd.DataFrame(rows)

    fake_sb = _FakeSupabase()
    dataset = {"id": "ds-1", "name": "Sales"}
    version = {"id": "ver-1", "version_no": 1}
    monitor = {
        "id": "mon-1",
        "date_column": "order_date",
        "granularity": "month",
        "window_periods": 8,
        "z_threshold": 3.5,
        "min_pct_change": 10.0,
    }
    metric_row = {
        "id": "met-1",
        "name": "Revenue",
        "definition_json": {"aggregation": "sum", "column": "amount", "filters": []},
    }
    fake_llm = FakeLLMClient(
        responses=[
            f"Revenue moved from 100.0 to 300.0 (delta 200.0), led by North (200.0). {STANDING_NOTE}"
        ]
    )

    res1 = evaluate_monitor(
        supabase=fake_sb,
        user_id="user-1",
        df=df,
        dataset=dataset,
        version=version,
        monitor=monitor,
        metric_row=metric_row,
        llm_client=fake_llm,
    )
    assert res1["alert"] is not None
    assert res1["alert"]["investigation_run_id"] is not None
    assert len(fake_sb.store["alerts"]) == 1
    assert len(fake_sb.store["analysis_runs"]) == 1

    # Second evaluation on the same version must be idempotent (still 1 alert)
    res2 = evaluate_monitor(
        supabase=fake_sb,
        user_id="user-1",
        df=df,
        dataset=dataset,
        version=version,
        monitor=monitor,
        metric_row=metric_row,
        llm_client=fake_llm,
    )
    assert res2.get("idempotent") is True
    assert len(fake_sb.store["alerts"]) == 1


def test_service_keeps_alert_even_if_investigation_fails(monkeypatch):
    rows = []
    for m in range(1, 9):
        rows.append({"order_date": f"2025-{m:02d}-01", "region": "North", "amount": 50.0})
        rows.append({"order_date": f"2025-{m:02d}-28", "region": "South", "amount": 50.0})
    rows.append({"order_date": "2025-09-01", "region": "North", "amount": 250.0})
    rows.append({"order_date": "2025-09-30", "region": "South", "amount": 50.0})
    df = pd.DataFrame(rows)

    def _boom(*args, **kwargs):
        raise RuntimeError("Simulated investigation crash")

    monkeypatch.setattr("app.monitoring.service._run_linked_investigation", _boom)

    fake_sb = _FakeSupabase()
    res = evaluate_monitor(
        supabase=fake_sb,
        user_id="user-1",
        df=df,
        dataset={"id": "ds-1", "name": "Sales"},
        version={"id": "ver-2", "version_no": 2},
        monitor={
            "id": "mon-1",
            "date_column": "order_date",
            "granularity": "month",
            "window_periods": 8,
            "z_threshold": 3.5,
            "min_pct_change": 10.0,
        },
        metric_row={
            "id": "met-1",
            "name": "Revenue",
            "definition_json": {"aggregation": "sum", "column": "amount", "filters": []},
        },
        llm_client=None,
    )
    assert res["alert"] is not None
    assert res["alert"]["investigation_run_id"] is None
    assert len(fake_sb.store["alerts"]) == 1


def test_monitor_on_avg_creates_alert_without_investigation():
    rows = []
    for m in range(1, 9):
        rows.append({"order_date": f"2025-{m:02d}-01", "region": "North", "amount": 100.0})
        rows.append({"order_date": f"2025-{m:02d}-28", "region": "South", "amount": 100.0})
    rows.append({"order_date": "2025-09-01", "region": "North", "amount": 500.0})
    rows.append({"order_date": "2025-09-30", "region": "South", "amount": 500.0})
    df = pd.DataFrame(rows)

    fake_sb = _FakeSupabase()
    res = evaluate_monitor(
        supabase=fake_sb,
        user_id="user-1",
        df=df,
        dataset={"id": "ds-1", "name": "Sales"},
        version={"id": "ver-avg", "version_no": 3},
        monitor={
            "id": "mon-avg",
            "date_column": "order_date",
            "granularity": "month",
            "window_periods": 8,
            "z_threshold": 3.5,
            "min_pct_change": 10.0,
        },
        metric_row={
            "id": "met-avg",
            "name": "Avg Order",
            "definition_json": {"aggregation": "avg", "column": "amount", "filters": []},
        },
        llm_client=None,
    )
    assert res["alert"] is not None
    assert res["alert"]["investigation_run_id"] is None
    assert (
        "Root-cause investigation is not available for avg metrics."
        in res["alert"]["message"]
    )
    assert len(fake_sb.store["analysis_runs"]) == 0


def test_patch_monitor_returns_metric_name(monkeypatch):
    class FakeMonQuery:
        def __init__(self, table_name: str):
            self.table_name = table_name

        def select(self, *args, **kwargs):
            return self

        def update(self, *args, **kwargs):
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
                return Resp([{"id": "ds-1", "user_id": "user-1"}])
            if self.table_name == "dataset_versions":
                return Resp([{"schema_json": [{"name": "order_date", "dtype": "object"}]}])
            if self.table_name == "monitors":
                return Resp(
                    [
                        {
                            "id": "mon-1",
                            "dataset_id": "ds-1",
                            "metric_id": "met-1",
                            "date_column": "order_date",
                            "granularity": "month",
                            "window_periods": 8,
                            "z_threshold": 3.5,
                            "min_pct_change": 10.0,
                            "enabled": False,
                        }
                    ]
                )
            if self.table_name == "metric_definitions":
                return Resp([{"id": "met-1", "name": "Revenue"}])
            return Resp([])

    class FakeMonSupabase:
        def table(self, name: str):
            return FakeMonQuery(name)

    monkeypatch.setattr("app.routers.monitoring.get_user_supabase_client", lambda token, s: FakeMonSupabase())
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(id="user-1", email="u@example.com", access_token="tok")
    app.dependency_overrides[get_settings] = lambda: Settings(supabase_url="https://example.supabase.co", supabase_anon_key="anon")
    try:
        client = TestClient(app)
        resp = client.patch("/datasets/ds-1/monitors/mon-1", json={"enabled": False})
        assert resp.status_code == 200
        assert resp.json()["monitor"]["metric_name"] == "Revenue"
    finally:
        app.dependency_overrides.clear()
