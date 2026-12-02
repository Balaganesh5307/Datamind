import { createClient } from "@/lib/supabase/client";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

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
  const res = await fetch(`${API_URL}/datasets`, {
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

  const res = await fetch(`${API_URL}/datasets`, {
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
  const res = await fetch(`${API_URL}/datasets/${datasetId}${query}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return handleResponse<DatasetDetailResponse>(res);
}

export async function renameDataset(
  datasetId: string,
  name: string
): Promise<DatasetItem> {
  const token = await getAccessToken();
  const res = await fetch(`${API_URL}/datasets/${datasetId}`, {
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
  const res = await fetch(`${API_URL}/datasets/${datasetId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
  await handleResponse<{ deleted: boolean }>(res);
}
