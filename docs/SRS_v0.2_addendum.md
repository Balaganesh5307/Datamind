# DataMind AI: SRS v0.2 Addendum (As-Built: Phases 5 & 6)

> This document describes what the repository **actually contains** as of Phases 1–6. It does not modify `docs/SRS.md` (v0.1) and documents implemented behavior directly from the codebase.

---

## 1. FR-5 Metric Definitions and Root Cause (As Implemented)

### 1.1 Structured Metric Definitions
- **FR-5.1** Users can create, list, edit, and delete structured metric definitions per dataset via `/datasets/{dataset_id}/metrics` and the **Business Context** tab on `/datasets/[id]`.
- **FR-5.2** Each metric definition is validated with Pydantic (`MetricDefinitionJson` in `backend/app/metrics.py`):
  - `aggregation`: one of `sum`, `count`, `count_distinct`, `avg`, `min`, `max`
  - `column`: target column name (`None` allowed only when `aggregation == "count"`)
  - `filters`: list of `{column, op, value}` where `op` is one of `eq`, `neq`, `in`, `gt`, `lt`, `between`
  - `date_column`: optional default date column name
- **FR-5.3** On create and update, `validate_metric_columns_against_schema` checks that `column`, `date_column`, and every `filters[*].column` exist in the latest `dataset_versions.schema_json` for that dataset, returning HTTP `400` if any column is missing.
- **FR-5.4** Metric names are unique per dataset (`unique (dataset_id, name)`).

### 1.2 Deterministic Root-Cause Investigation
- **FR-5.5** Users trigger period-over-period contribution analysis from the **Investigate a change** panel on `/datasets/[id]/analyst` (calling `POST /datasets/{dataset_id}/investigate`), selecting either a saved metric definition or an ad-hoc `aggregation` + `column`, a `date_column`, and two explicit date ranges (`current_start..current_end` vs `previous_start..previous_end`).
- **FR-5.6** `compute_contribution_analysis` (`backend/app/rootcause/contribution.py`) runs deterministically in Pandas, computing period values, absolute/percentage delta, filtered row-count changes, and per-dimension breakdowns, with a built-in sum-of-deltas invariant check.
- **FR-5.7** `narrate_contribution_analysis` (`backend/app/rootcause/narrate.py`) makes one LLM call receiving only the computed tables (headline + top 3 dimensions, top 5 values each), appends the standing note `"This shows what the data contains, not proven causes."` if absent, and runs Phase 4 `check_numbers_in_answer` against the narration.
- **FR-5.8** Every investigation is saved as a row in `public.analysis_runs` with `verification_status`, `verification_json`, `evidence_json`, and `result_json` (including `investigation` and a bar chart payload), so it appears in **Audit History** (`/datasets/[id]/history`) and reopens identically via `GET /runs/{id}`.

---

## 2. FR-6 Monitors and Alerts (As Implemented)

- **FR-6.1** Users can create, list, edit, enable/disable, delete, and manually run metric monitors per dataset via `/datasets/{dataset_id}/monitors`, `POST /monitors/{monitor_id}/run`, and the **Monitors** tab on `/datasets/[id]`.
- **FR-6.2** Monitors require a saved `metric_id` from `public.metric_definitions` (monitors on raw columns without a saved metric are not supported).
- **FR-6.3** Enabled monitors are evaluated:
  1. Automatically via FastAPI `BackgroundTasks` (`evaluate_monitors_for_version_bg`) after `POST /datasets` uploads a new dataset version and stores its quality report.
  2. Manually via `POST /monitors/{monitor_id}/run` (which returns the full detection detail even when no alert fires).
- **FR-6.4** When an anomaly is detected, `evaluate_monitor` creates an idempotent alert row in `public.alerts` (unique per `(monitor_id, dataset_version_id)`), templates the alert message strictly from computed numbers, and runs Phase 5 `compute_contribution_analysis` + `narrate_contribution_analysis` (comparing the latest complete period vs the previous complete period), linking the resulting `analysis_runs.id` via `investigation_run_id`. Failures in the linked investigation are logged as warnings and do not prevent alert creation.
- **FR-6.5** Users view alerts on `/alerts` (**Anomaly Monitor**), inspect individual alerts on `/alerts/[id]`, update status (`new` | `read` | `dismissed`) via `PATCH /alerts/{alert_id}`, and see the unread count polled every 60 seconds in the navbar bell (`GET /alerts/unread-count`).

---

## 3. New Tables (`005_metrics.sql` and `006_monitoring.sql`)

### 3.1 `public.metric_definitions` (`backend/migrations/005_metrics.sql`)
- **Columns**:
  - `id uuid primary key default gen_random_uuid()`
  - `user_id uuid not null references auth.users(id) on delete cascade`
  - `dataset_id uuid not null references public.datasets(id) on delete cascade`
  - `name text not null`
  - `description text not null default ''`
  - `definition_json jsonb not null`
  - `created_at timestamptz not null default now()`
  - `updated_at timestamptz not null default now()`
- **Constraints & Indexes**:
  - `unique (dataset_id, name)`
  - `idx_metric_definitions_dataset_id` on `(dataset_id)`
- **RLS**: Enabled; `SELECT`, `INSERT`, `UPDATE`, `DELETE` policies for `authenticated` with `auth.uid() = user_id`.

### 3.2 `public.monitors` (`backend/migrations/006_monitoring.sql`)
- **Columns**:
  - `id uuid primary key default gen_random_uuid()`
  - `user_id uuid not null references auth.users(id) on delete cascade`
  - `dataset_id uuid not null references public.datasets(id) on delete cascade`
  - `metric_id uuid not null references public.metric_definitions(id) on delete cascade`
  - `date_column text not null`
  - `granularity text not null check (granularity in ('day', 'week', 'month'))`
  - `window_periods integer not null default 8 check (window_periods >= 2)`
  - `z_threshold numeric not null default 3.5 check (z_threshold > 0)`
  - `min_pct_change numeric not null default 10 check (min_pct_change >= 0)`
  - `enabled boolean not null default true`
  - `created_at timestamptz not null default now()`
- **Constraints & Indexes**:
  - `unique (dataset_id, metric_id, granularity)`
  - `idx_monitors_dataset_id` on `(dataset_id)`
  - `idx_monitors_user_id` on `(user_id)`
- **RLS**: Enabled; `SELECT`, `INSERT`, `UPDATE`, `DELETE` policies for `authenticated` with `auth.uid() = user_id`.

### 3.3 `public.alerts` (`backend/migrations/006_monitoring.sql`)
- **Columns**:
  - `id uuid primary key default gen_random_uuid()`
  - `monitor_id uuid not null references public.monitors(id) on delete cascade`
  - `user_id uuid not null references auth.users(id) on delete cascade`
  - `dataset_version_id uuid not null references public.dataset_versions(id) on delete cascade`
  - `period_start date not null`
  - `period_end date not null`
  - `observed numeric not null`
  - `expected numeric not null`
  - `pct_change numeric`
  - `robust_z numeric`
  - `direction text not null check (direction in ('up', 'down'))`
  - `message text not null`
  - `status text not null default 'new' check (status in ('new', 'read', 'dismissed'))`
  - `investigation_run_id uuid references public.analysis_runs(id) on delete set null`
  - `created_at timestamptz not null default now()`
- **Constraints & Indexes**:
  - `unique (monitor_id, dataset_version_id)`
  - `idx_alerts_user_status_created` on `(user_id, status, created_at desc)`
- **RLS**: Enabled; `SELECT`, `INSERT`, `UPDATE`, `DELETE` policies for `authenticated` with `auth.uid() = user_id`.

---

## 4. New Endpoints (All Require Valid Supabase JWT)

### 4.1 Metrics (`backend/app/routers/metrics.py`)
- `GET /datasets/{dataset_id}/metrics` -> `{"metrics": [...]}`
- `POST /datasets/{dataset_id}/metrics` (`201 Created`)
  - Body: `{"name": str, "description": str, "definition_json": MetricDefinitionJson}`
  - Response: `{"metric": {...}}`
- `PATCH /datasets/{dataset_id}/metrics/{metric_id}`
  - Body: `{"name"?: str, "description"?: str, "definition_json"?: MetricDefinitionJson}`
  - Response: `{"metric": {...}}`
- `DELETE /datasets/{dataset_id}/metrics/{metric_id}` -> `{"deleted": true, "id": metric_id}`

### 4.2 Root-Cause Investigation (`backend/app/routers/investigate.py`)
- `POST /datasets/{dataset_id}/investigate`
  - Body: `{"metric_name"?: str, "aggregation"?: "sum"|"count"|"count_distinct"|"avg"|"min"|"max", "column"?: str, "date_column": str, "current_start": str, "current_end": str, "previous_start": str, "previous_end": str, "conversation_id"?: str}`
  - Response: `{"run": {...}}` (full `analysis_runs` row)
- *(Note: `POST /conversations` in `backend/app/routers/conversations.py` also returns `"date_bounds": {col_name: "YYYY-MM-DD"}` alongside `"conversation"`, `"dataset"`, and `"version"`.)*

### 4.3 Monitors & Alerts (`backend/app/routers/monitoring.py`)
- `GET /datasets/{dataset_id}/monitors` -> `{"monitors": [...]}` (enriched with `metric_name`)
- `POST /datasets/{dataset_id}/monitors` (`201 Created`)
  - Body: `{"metric_id": str, "date_column": str, "granularity": "day"|"week"|"month", "window_periods": int=8, "z_threshold": float=3.5, "min_pct_change": float=10.0, "enabled": bool=true}`
  - Response: `{"monitor": {...}}`
- `PATCH /datasets/{dataset_id}/monitors/{monitor_id}`
  - Body: partial `{date_column, granularity, window_periods, z_threshold, min_pct_change, enabled}`
  - Response: `{"monitor": {...}}`
- `DELETE /datasets/{dataset_id}/monitors/{monitor_id}` -> `{"deleted": true, "id": monitor_id}`
- `POST /monitors/{monitor_id}/run` -> `{"detection": {...}, "alert": {...}|null}`
- `GET /alerts` (optional query `?status=new|read|dismissed`) -> `{"alerts": [...]}` (newest first, enriched with `dataset_id`, `dataset_name`, `metric_name`, `granularity`)
- `GET /alerts/unread-count` -> `{"unread_count": int}`
- `GET /alerts/{alert_id}` -> `{"alert": {...}, "monitor": {...}|null, "dataset": {...}|null, "metric": {...}|null, "series": [...], "investigation_run": {...}|null}`
- `PATCH /alerts/{alert_id}`
  - Body: `{"status": "new"|"read"|"dismissed"}`
  - Response: `{"alert": {...}}`

---

## 5. New Frontend Pages and Components

- **Dataset Detail — Business Context Tab** (`frontend/src/components/BusinessContextTab.tsx` on `/datasets/[id]`):
  - Create/edit/delete form with name, description, aggregation dropdown, column dropdown from `schema_json`, optional date column dropdown, and dynamic filter rows (`eq`, `neq`, `in`, `gt`, `lt`, `between`).
  - List of saved metrics with edit/delete actions.
- **Dataset Detail — Monitors Tab** (`frontend/src/components/MonitorsTab.tsx` on `/datasets/[id]`):
  - Create/edit/delete form (saved metric dropdown, date column dropdown, granularity dropdown, `window_periods=8`, `z_threshold=3.5`, `min_pct_change=10`).
  - Monitor list with Enable/Disable toggle and **Run now** button.
  - Detection detail card showing status badge, `observed`, `expected`, `robust_z`, `pct_change`, `rules_applied`, `partial_skipped` note, and link to created alert if triggered.
- **AI Analyst — Investigate a change Panel** (`frontend/src/components/InvestigatePanel.tsx` on `/datasets/[id]/analyst`):
  - Expandable form to select a saved metric or custom `aggregation` + `column`, `date_column`, and two periods (defaulting to last full month vs the month before, anchored on `date_bounds[date_column]`).
  - Renders results in the chat thread with headline metrics (`previous_value`, `current_value`, `total_delta`, `pct_change`, filtered row count change), ECharts bar chart, narration, verification badge, and expandable `VerificationPanel`.
- **Navbar Alerts Bell** (`frontend/src/components/Navbar.tsx`):
  - Bell link to `/alerts` displaying unread count (`status == 'new'`), polled every `60000` ms.
- **Anomaly Monitor Page** (`/alerts`, `frontend/src/app/alerts/page.tsx`):
  - Lists alerts newest first with unread (`new`) rows highlighted, status filter buttons (`all`, `new`, `read`, `dismissed`), and visible notice: `"Anomalies are statistical flags for review, not proven problems."`
- **Alert Detail Page** (`/alerts/[id]`, `frontend/src/app/alerts/[id]/page.tsx`):
  - Displays alert message, observed/expected/robust_z/pct_change summary, ECharts line chart of `series` with the anomalous `period_start` highlighted in red, **Mark Read** / **Dismiss** buttons, linked root-cause investigation (`VerificationBadge`, headline, ECharts bar chart, `VerificationPanel`), and the statistical-flag notice.

---

## 6. Detection Rules (Exactly as Coded)

Implemented in `backend/app/monitoring/series.py` and `backend/app/monitoring/detect.py`:

1. **Period Buckets** (`series.py`):
   - Parses `date_column` with `pd.to_datetime(..., errors="coerce", format="mixed")`; rows with unparseable/null dates are excluded.
   - `max_date` is `parsed_dates[valid_mask].max().date()` (from the dataset, never today's date).
   - Buckets use Pandas periods: `day` -> `D`, `week` -> `W-SUN` (Monday–Sunday), `month` -> `M` (1st to last calendar day of month).
   - Metric filters are applied via Phase 5 `_apply_filters`, and each bucket present in the dataset's date range is aggregated via `_compute_period_metric`.
2. **Partial-Period Handling** (`series.py`):
   - A bucket is marked `is_partial = (max_date < period_end)`.
   - Partial buckets are excluded from `complete_buckets`; the last partial bucket (if any) is returned as `partial_skipped`.
3. **History Window & Baseline** (`detect.py`):
   - Requires `len(complete_buckets) >= window_periods + 1` (default `window_periods = 8`). Otherwise returns `status = "insufficient_history"`, `alert = False`.
   - `latest = complete_buckets[-1]`, `trailing = complete_buckets[-(window_periods + 1) : -1]`.
   - `expected = statistics.median(trailing_vals)`
   - `mad = statistics.median([abs(x - expected) for x in trailing_vals])`
4. **Thresholds & Edge Cases** (`detect.py`):
   - Defaults: `window_periods = 8`, `z_threshold = 3.5`, `min_pct_change = 10.0`.
   - `expected == 0.0`: `expected_is_zero = True`, `pct_change = None`.
   - `expected != 0.0`: `pct_change = round(((observed - expected) / abs(expected)) * 100.0, 4)`.
   - `mad == 0.0`: `mad_zero_fallback = True`, `robust_z = None`. If `expected_is_zero`, `is_alert = False`; else `is_alert = (direction != "none") and (abs(pct_change) >= min_pct_change)`.
   - `mad > 0.0`: `robust_z = round(0.6745 * (observed - expected) / mad, 4)`. If `expected_is_zero`, `is_alert = (observed != 0.0) and (abs(robust_z) >= z_threshold)`; else `is_alert = (abs(robust_z) >= z_threshold) and (abs(pct_change) >= min_pct_change)`.

---

## 7. Contribution Analysis Rules (Exactly as Coded)

Implemented in `backend/app/rootcause/contribution.py` and `backend/app/rootcause/narrate.py`:

1. **Period Slicing & Filtering**:
   - Slices `df` by `date_column` into `curr_raw` (`current_start <= dt <= current_end`) and `prev_raw` (`previous_start <= dt <= previous_end`), then applies metric `filters` via `_apply_filters` to produce `curr_df` and `prev_df`.
   - Reports `current_row_count`, `previous_row_count`, `row_count_delta`, and `filtered_row_set_direction` (`"grew"`, `"shrank"`, or `"unchanged"`).
2. **Candidate Dimension Selection**:
   - Iterates over columns in `concat([curr_df, prev_df])`, excluding `date_column`, `metric_column`, columns matching `ID_COLUMN_PATTERN` (`id`, `_id`, `code`, `number`), numeric columns (except `bool`), and `datetime64` columns.
   - Maps `NaN`/`None` to `"(NULL)"`, converts to `str`, and selects columns with `2 <= nunique <= 30`.
3. **Per-Value Breakdown & Ranking**:
   - For every distinct value appearing in either period: computes `current`, `previous`, `delta = current - previous`, `share_of_total_delta = delta / total_delta` (or `None` if `total_delta` is `None` or `0`), and `presence` (`"current_only"`, `"previous_only"`, or `"both"`).
   - Values within each dimension are sorted by `abs(delta)` descending.
   - Dimensions are ranked descending by `explained_top3_abs`: the sum of `abs(delta)` for the top 3 values moving in the same sign direction as `total_delta` (or top 3 by `abs(delta)` if `total_delta == 0`).
4. **Invariant Check & Edge Cases**:
   - For each dimension, checks `abs(sum(value.delta) - total_delta) <= max(0.005 * abs(total_delta), 1e-6)`. If `total_delta is None` or any dimension fails, `overall_invariant_passed = False`.
   - When `curr_rows == 0` or `prev_rows == 0`: `sum`/`count`/`count_distinct` return `0.0`, `avg`/`min`/`max` return `None`; adds an `edge_case_notes` entry.
   - When `previous_value == 0`: `pct_change = None` and adds an `edge_case_notes` entry.
5. **Narration**:
   - Passes only headline + top 3 dimensions (top 5 values each) + `edge_case_notes` to `LLMClient.generate`. Appends `"This shows what the data contains, not proven causes."` if missing, and runs `check_numbers_in_answer` against all numbers in the headline and top tables.

---

## 8. Metric Definitions in SQL Prompt and Verification Recompute

1. **SQL Prompt Flow**:
   - `POST /conversations/{id}/ask` loads all `metric_definitions` for `version["dataset_id"]` and passes them to `run_analysis_question` -> `build_sql_prompt` (`backend/app/analyst/prompt.py`).
   - `render_metric_plain_text` formats each metric as `"{name}: {agg} of {col} where ..."` under a `"Business definitions:"` block in the system prompt, instructing the LLM to apply the exact aggregation, column, and filters when the metric name is mentioned.
2. **Verification Recompute Flow**:
   - `run_analysis_question` passes `metric_definitions` to `extract_analysis_spec` (`backend/app/verification/spec.py`), which asks the LLM to set `metric_name` if the question uses a defined metric (without trusting the LLM to restate filters).
   - `run_independent_recomputation` (`backend/app/verification/recompute.py`) calls `resolve_spec_with_metrics(spec, metric_definitions)`: when `spec.metric_name` matches a stored metric (case-insensitive), it deterministically overwrites `column`, `operation` (or `period_over_period.metric_operation`), and prepends the stored `filters` (deduplicating identical filters) before running `execute_spec_with_pandas`.
   - The matched metric name and definition are stored in `evidence_json["metric_used"]`.

---

## 9. Environment Variables and Config Files Added Since v0.1

- **`backend/.env.example`** (`backend/app/config.py`):
  - `GEMINI_API_KEY`
  - `GEMINI_MODEL` (default `gemini-3.5-flash-lite`)
  - `GEMINI_TIMEOUT_SECONDS` (default `30.0`)
  - `DATAMIND_FAULT_INJECTION` (optional, unset by default; `"answer"` or `"result"`)
- **`backend/app/quality/quality_config.json`**:
  - `weights`: `completeness` (`0.35`), `uniqueness` (`0.20`), `validity` (`0.25`), `consistency` (`0.20`)
  - `thresholds`: `iqr_multiplier` (`1.5`), `zscore_cutoff` (`3.0`)
- **`frontend/.env.example`**:
  - `NEXT_PUBLIC_API_URL=/api` (paired with `rewrites()` in `frontend/next.config.ts` mapping `/api/:path*` to `http://127.0.0.1:8000/:path*`).

---

## 10. Deviations from v0.1

- **No Redis or Celery**: SRS v0.1 Section 10 mentioned introducing Redis and Celery for anomaly detection and scheduled monitoring. As implemented, there is no Redis, Celery, cron, or polling scheduler; monitors run in a FastAPI `BackgroundTask` after dataset version upload and on manual `POST /monitors/{id}/run`.
- **Phase 3 Schema Columns**: `verification_status`, `verification_json`, and `evidence_json` were created in `003_analyst.sql` (nullable) and populated starting in Phase 4.
- **Gemini Model & Client**: `GeminiClient` calls the Gemini REST API (`generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`) via `httpx` with default model `gemini-3.5-flash-lite`.
- **Frontend API Proxy**: Browser requests call `/api/*` via Next.js `rewrites()` in `frontend/next.config.ts` rather than calling `http://localhost:8000` directly.

---

## 11. Known Gaps and Doubts

- **No `TODO` or `FIXME` comments** were found in `backend/app/` or `frontend/src/`.
- **Background task JWT lifetime**: `evaluate_monitors_for_version_bg` receives the user's `access_token` from `POST /datasets` to create an RLS-scoped Supabase client; if a token is within seconds of expiring during a large upload, background DB/Storage calls could fail with 401.
- **Alert detail series recomputation**: `GET /alerts/{alert_id}` downloads the stored file for `alert["dataset_version_id"]` and recomputes `compute_metric_series` on read to render the line chart, rather than reading a pre-saved series snapshot from `alerts`.
- **Investigate endpoint verification scope**: `POST /datasets/{id}/investigate` runs the contribution sum invariant and `check_numbers_in_answer`, but does not invoke `check_percentage_change` separately.
- **Non-additive metrics in contribution analysis**: For `avg`, `min`, `max`, and `count_distinct`, subgroup values do not sum to the overall period value, so `invariant_passed` will evaluate to `False` and mark the investigation `failed`.
- **Monitor `metric_name` on update**: `PATCH /datasets/{id}/monitors/{monitor_id}` returns the updated `monitors` row without enriching `metric_name` (unlike `GET` and `POST`).
- **Next.js 16 `middleware.ts` deprecation**: `frontend/src/middleware.ts` triggers a Next.js 16 build/dev warning recommending migration to `proxy.ts`.

---

## 12. Section References

The Phase 5 and Phase 6 build prompts referenced section numbers (`4.2`, `2.4`, `2.1-2.5`, `2.8`) from an earlier concept document rather than `docs/SRS.md` v0.1 (where Phase 1–4 functional requirements are numbered `FR-1` through `FR-4` and Sections `2.1–2.5`/`2.8`/`4.2` do not exist). No code in the repository depends on those section numbers.
