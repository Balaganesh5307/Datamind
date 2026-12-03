import { createClient } from "@/lib/supabase/client";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "/api";

export interface SchemaColumn {
  name: string;
  dtype: string;
}

export interface DatasetVersion {
  id: string;
  dataset_id: string;
  version_no: number;
  storage_path: string;
  row_count: number;
  column_count: number;
  schema_json: SchemaColumn[];
  created_at: string;
}

export interface DatasetItem {
  id: string;
  user_id: string;
  name: string;
  created_at: string;
  version_count?: number;
  latest_version?: DatasetVersion | null;
}

export interface DatasetDetailResponse {
  dataset: DatasetItem;
  versions: DatasetVersion[];
  selected_version: DatasetVersion;
  preview_rows: Record<string, string | number | boolean | null>[];
}

export interface QualityMetricDetail {
  score: number;
  weight: number;
  formula: string;
  details: string;
}

export interface ColumnProfile {
  name: string;
  dtype: string;
  inferred_type: string;
  unique_count: number;
  missing_count: number;
  min: number | null;
  max: number | null;
  mean: number | null;
  median: number | null;
}

export interface QualityIssue {
  issue_type: string;
  column: string | null;
  count: number;
  example_rows: number[];
  details: string;
}

export interface QualityReport {
  id: string;
  dataset_version_id: string;
  overall_score: number;
  metrics_json: {
    metrics: Record<string, QualityMetricDetail>;
    profile: {
      row_count: number;
      column_count: number;
      duplicate_row_count: number;
      columns: ColumnProfile[];
    };
  };
  issues_json: QualityIssue[];
  config_json: {
    weights: Record<string, number>;
    thresholds: Record<string, number>;
  };
  created_at: string;
}

export interface QualityReportResponse {
  dataset: DatasetItem;
  version: DatasetVersion;
  report: QualityReport;
}

export interface ChartSuggestion {
  type: "bar" | "line" | "none";
  x_key?: string;
  y_key?: string;
}

export interface AnalysisResultPayload {
  columns: string[];
  rows: Record<string, string | number | boolean | null>[];
  row_count: number;
  truncated: boolean;
  chart?: ChartSuggestion;
  investigation?: {
    headline: {
      current_value: number | null;
      previous_value: number | null;
      total_delta: number | null;
      pct_change: number | null;
      current_row_count: number;
      previous_row_count: number;
      row_count_delta: number;
      filtered_row_set_direction: string;
    };
    dimensions: {
      dimension: string;
      invariant_passed: boolean;
      explained_top3_share: number;
      values: {
        value: string;
        current: number;
        previous: number;
        delta: number;
        share_of_total_delta: number | null;
        presence: string;
      }[];
    }[];
    edge_case_notes?: string[];
  };
}

export interface VerificationCheckDetail {
  status?: string;
  details?: string;
  items?: { raw: string; passed: boolean; matched_value: number | null }[];
  spec?: Record<string, unknown>;
}

export interface AnalysisRun {
  id: string;
  conversation_id: string;
  question: string;
  generated_sql: string | null;
  result_json: AnalysisResultPayload | null;
  answer_text: string | null;
  verification_status: "verified" | "partially_verified" | "failed" | null;
  verification_json: {
    status?: string;
    error?: string;
    checks?: Record<string, VerificationCheckDetail>;
    uncertainty_notes?: string[];
  } | null;
  evidence_json: {
    execution_id?: string;
    dataset_name?: string;
    dataset_version?: number;
    tables?: string[];
    columns_used?: string[];
    aggregate_operations?: string[];
    filters?: string[];
    group_by?: string[];
    date_range?: string[] | null;
    formula_description?: string;
    result_summary?: {
      columns: string[];
      row_count: number;
      truncated: boolean;
    };
  } | null;
  error: string | null;
  duration_ms: number | null;
  created_at: string;
}

export interface ConversationItem {
  id: string;
  user_id: string;
  dataset_version_id: string;
  created_at: string;
}

export interface MetricFilterItem {
  column: string;
  op: "eq" | "neq" | "in" | "gt" | "lt" | "between";
  value: string | number | (string | number)[];
}

export interface MetricDefinitionJson {
  aggregation: "sum" | "count" | "count_distinct" | "avg" | "min" | "max";
  column: string | null;
  filters: MetricFilterItem[];
  date_column: string | null;
}

export interface MetricDefinition {
  id: string;
  user_id: string;
  dataset_id: string;
  name: string;
  description: string;
  definition_json: MetricDefinitionJson;
  created_at: string;
  updated_at: string;
}

export interface MonitorItem {
  id: string;
  user_id: string;
  dataset_id: string;
  metric_id: string;
  metric_name?: string;
  date_column: string;
  granularity: "day" | "week" | "month";
  window_periods: number;
  z_threshold: number;
  min_pct_change: number;
  enabled: boolean;
  created_at: string;
}

export interface SeriesBucket {
  period_start: string;
  period_end: string;
  value: number;
  row_count: number;
  is_partial: boolean;
}

export interface DetectionDetail {
  status: "alert" | "normal" | "insufficient_history";
  alert: boolean;
  latest_period: SeriesBucket | null;
  previous_period: SeriesBucket | null;
  observed: number | null;
  expected: number | null;
  mad: number | null;
  robust_z: number | null;
  pct_change: number | null;
  direction: "up" | "down" | null;
  mad_zero_fallback: boolean;
  expected_is_zero: boolean;
  series_used: SeriesBucket[];
  partial_skipped: SeriesBucket | null;
  rules_applied: string[];
}

export interface AlertItem {
  id: string;
  monitor_id: string;
  user_id: string;
  dataset_version_id: string;
  period_start: string;
  period_end: string;
  observed: number;
  expected: number;
  pct_change: number | null;
  robust_z: number | null;
  direction: "up" | "down";
  message: string;
  status: "new" | "read" | "dismissed";
  investigation_run_id: string | null;
  created_at: string;
  dataset_id?: string;
  dataset_name?: string;
  metric_name?: string;
  granularity?: string;
}

export interface AlertDetailResponse {
  alert: AlertItem;
  monitor: MonitorItem | null;
  dataset: { id: string; name: string } | null;
  metric: MetricDefinition | null;
  series: SeriesBucket[];
  investigation_run: AnalysisRun | null;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function getAccessToken(): Promise<string> {
  const supabase = createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();

  if (!session?.access_token) {
    throw new ApiError("Your session has expired. Please log in again.", 401);
  }
  return session.access_token;
}

async function apiFetch(input: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, init);
  } catch (err) {
    if (err instanceof TypeError) {
      throw new ApiError(
        `Cannot reach backend API at ${API_URL}. Make sure the FastAPI server is running on port 8000.`,
        0
      );
    }
    throw err;
  }
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let message = `Request failed with status ${res.status}.`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") {
        message = body.detail;
      } else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
        message = body.detail[0].msg;
      }
    } catch {
      // keep default status message
    }
    throw new ApiError(message, res.status);
  }
  return res.json() as Promise<T>;
}

export async function listDatasets(): Promise<DatasetItem[]> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const data = await handleResponse<{ datasets: DatasetItem[] }>(res);
  return data.datasets;
}

export async function uploadDataset(
  file: File,
  options?: { name?: string; datasetId?: string }
): Promise<{ dataset: DatasetItem; version: DatasetVersion }> {
  const token = await getAccessToken();
  const formData = new FormData();
  formData.append("file", file);
  if (options?.name) {
    formData.append("name", options.name);
  }
  if (options?.datasetId) {
    formData.append("dataset_id", options.datasetId);
  }

  const res = await apiFetch(`${API_URL}/datasets`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: formData,
  });
  return handleResponse<{ dataset: DatasetItem; version: DatasetVersion }>(res);
}

export async function getDatasetDetail(
  datasetId: string,
  versionNo?: number
): Promise<DatasetDetailResponse> {
  const token = await getAccessToken();
  const query = versionNo !== undefined ? `?version_no=${versionNo}` : "";
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}${query}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return handleResponse<DatasetDetailResponse>(res);
}

export async function renameDataset(
  datasetId: string,
  name: string
): Promise<DatasetItem> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ name }),
  });
  const data = await handleResponse<{ dataset: DatasetItem }>(res);
  return data.dataset;
}

export async function deleteDataset(datasetId: string): Promise<void> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
  await handleResponse<{ deleted: boolean }>(res);
}

export async function getDatasetQuality(
  datasetId: string
): Promise<QualityReportResponse> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/quality`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return handleResponse<QualityReportResponse>(res);
}

export async function recomputeDatasetQuality(
  datasetId: string
): Promise<QualityReportResponse> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/quality/recompute`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });
  return handleResponse<QualityReportResponse>(res);
}

export async function createConversation(datasetId: string): Promise<{
  conversation: ConversationItem;
  dataset: { id: string; name: string };
  version: DatasetVersion;
  date_bounds?: Record<string, string>;
}> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/conversations`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ dataset_id: datasetId }),
  });
  return handleResponse(res);
}

export async function askConversationQuestion(
  conversationId: string,
  question: string
): Promise<AnalysisRun> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/conversations/${conversationId}/ask`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ question }),
  });
  const data = await handleResponse<{ run: AnalysisRun }>(res);
  return data.run;
}

export async function listConversationRuns(
  conversationId: string
): Promise<{ conversation: ConversationItem; runs: AnalysisRun[] }> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/conversations/${conversationId}/runs`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return handleResponse(res);
}

export async function listDatasetRuns(
  datasetId: string
): Promise<{ dataset: DatasetItem; runs: AnalysisRun[] }> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/runs`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return handleResponse(res);
}

export async function getRunDetail(runId: string): Promise<{
  run: AnalysisRun;
  conversation: ConversationItem;
  dataset: { id: string; name: string } | null;
  version: { id: string; dataset_id: string; version_no: number; created_at: string } | null;
}> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/runs/${runId}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return handleResponse(res);
}

export async function listMetrics(datasetId: string): Promise<MetricDefinition[]> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/metrics`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const data = await handleResponse<{ metrics: MetricDefinition[] }>(res);
  return data.metrics;
}

export async function createMetric(
  datasetId: string,
  payload: {
    name: string;
    description: string;
    definition_json: MetricDefinitionJson;
  }
): Promise<MetricDefinition> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/metrics`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  const data = await handleResponse<{ metric: MetricDefinition }>(res);
  return data.metric;
}

export async function updateMetric(
  datasetId: string,
  metricId: string,
  payload: {
    name?: string;
    description?: string;
    definition_json?: MetricDefinitionJson;
  }
): Promise<MetricDefinition> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/metrics/${metricId}`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  const data = await handleResponse<{ metric: MetricDefinition }>(res);
  return data.metric;
}

export async function deleteMetric(
  datasetId: string,
  metricId: string
): Promise<void> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/metrics/${metricId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
  await handleResponse<{ deleted: boolean }>(res);
}

export async function investigateDatasetChange(
  datasetId: string,
  payload: {
    metric_name?: string;
    aggregation?: MetricDefinitionJson["aggregation"];
    column?: string | null;
    date_column: string;
    current_start: string;
    current_end: string;
    previous_start: string;
    previous_end: string;
    conversation_id?: string;
  }
): Promise<AnalysisRun> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/investigate`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  const data = await handleResponse<{ run: AnalysisRun }>(res);
  return data.run;
}

export async function listMonitors(datasetId: string): Promise<MonitorItem[]> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/monitors`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const data = await handleResponse<{ monitors: MonitorItem[] }>(res);
  return data.monitors;
}

export async function createMonitor(
  datasetId: string,
  payload: {
    metric_id: string;
    date_column: string;
    granularity: "day" | "week" | "month";
    window_periods: number;
    z_threshold: number;
    min_pct_change: number;
    enabled: boolean;
  }
): Promise<MonitorItem> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/monitors`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  const data = await handleResponse<{ monitor: MonitorItem }>(res);
  return data.monitor;
}

export async function updateMonitor(
  datasetId: string,
  monitorId: string,
  payload: Partial<{
    date_column: string;
    granularity: "day" | "week" | "month";
    window_periods: number;
    z_threshold: number;
    min_pct_change: number;
    enabled: boolean;
  }>
): Promise<MonitorItem> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/monitors/${monitorId}`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  const data = await handleResponse<{ monitor: MonitorItem }>(res);
  return data.monitor;
}

export async function deleteMonitor(
  datasetId: string,
  monitorId: string
): Promise<void> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/datasets/${datasetId}/monitors/${monitorId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
  await handleResponse<{ deleted: boolean }>(res);
}

export async function runMonitorNow(
  monitorId: string
): Promise<{ detection: DetectionDetail; alert: AlertItem | null }> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/monitors/${monitorId}/run`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });
  return handleResponse(res);
}

export async function listAlerts(
  status?: "new" | "read" | "dismissed"
): Promise<AlertItem[]> {
  const token = await getAccessToken();
  const q = status ? `?status=${status}` : "";
  const res = await apiFetch(`${API_URL}/alerts${q}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const data = await handleResponse<{ alerts: AlertItem[] }>(res);
  return data.alerts;
}

export async function getUnreadAlertCount(): Promise<number> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/alerts/unread-count`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const data = await handleResponse<{ unread_count: number }>(res);
  return data.unread_count;
}

export async function getAlertDetail(alertId: string): Promise<AlertDetailResponse> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/alerts/${alertId}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return handleResponse(res);
}

export async function updateAlertStatus(
  alertId: string,
  status: "new" | "read" | "dismissed"
): Promise<AlertItem> {
  const token = await getAccessToken();
  const res = await apiFetch(`${API_URL}/alerts/${alertId}`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ status }),
  });
  const data = await handleResponse<{ alert: AlertItem }>(res);
  return data.alert;
}
