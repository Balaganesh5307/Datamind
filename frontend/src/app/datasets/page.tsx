"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import {
  Check,
  FileSpreadsheet,
  Pencil,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import { Navbar } from "@/components/Navbar";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  deleteDataset,
  listDatasets,
  renameDataset,
  uploadDataset,
  type DatasetItem,
} from "@/lib/api";

const MAX_BYTES = 50 * 1024 * 1024;
const ALLOWED_EXTS = [".csv", ".xlsx"];

export default function DatasetsPage() {
  const [datasets, setDatasets] = useState<DatasetItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  // Upload state
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [customName, setCustomName] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);

  // Rename state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingName, setEditingName] = useState("");
  const [actionBusyId, setActionBusyId] = useState<string | null>(null);

  const fetchDatasets = useCallback(async () => {
    setListError(null);
    try {
      const items = await listDatasets();
      setDatasets(items);
    } catch (err) {
      setListError(
        err instanceof Error ? err.message : "Failed to load datasets."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    listDatasets()
      .then((items) => {
        if (active) setDatasets(items);
      })
      .catch((err) => {
        if (active) {
          setListError(err instanceof Error ? err.message : "Failed to load datasets.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  function validateFileClient(file: File): string | null {
    const lower = file.name.toLowerCase();
    const hasValidExt = ALLOWED_EXTS.some((ext) => lower.endsWith(ext));
    if (!hasValidExt) {
      return "Unsupported file type. Only .csv and .xlsx files are allowed.";
    }
    if (file.size === 0) {
      return "Uploaded file is empty.";
    }
    if (file.size > MAX_BYTES) {
      return "File exceeds the maximum allowed size of 50 MB.";
    }
    return null;
  }

  async function handleFileUpload(file: File) {
    setUploadError(null);
    setUploadSuccess(null);

    const clientErr = validateFileClient(file);
    if (clientErr) {
      setUploadError(clientErr);
      return;
    }

    setUploading(true);
    try {
      const result = await uploadDataset(file, {
        name: customName.trim() || undefined,
      });
      setCustomName("");
      setUploadSuccess(
        `Uploaded "${result.dataset.name}" (v${result.version.version_no} — ${result.version.row_count.toLocaleString()} rows, ${result.version.column_count} columns).`
      );
      await fetchDatasets();
    } catch (err) {
      setUploadError(
        err instanceof Error ? err.message : "Failed to upload dataset."
      );
    } finally {
      setUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  }

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      void handleFileUpload(file);
    }
  }

  async function handleRenameSubmit(id: string) {
    const trimmed = editingName.trim();
    if (!trimmed) {
      setListError("Dataset name cannot be empty.");
      return;
    }
    setActionBusyId(id);
    setListError(null);
    try {
      await renameDataset(id, trimmed);
      setEditingId(null);
      await fetchDatasets();
    } catch (err) {
      setListError(
        err instanceof Error ? err.message : "Failed to rename dataset."
      );
    } finally {
      setActionBusyId(null);
    }
  }

  async function handleDelete(ds: DatasetItem) {
    if (
      !window.confirm(
        `Delete "${ds.name}" and all of its versions? This cannot be undone.`
      )
    ) {
      return;
    }
    setActionBusyId(ds.id);
    setListError(null);
    try {
      await deleteDataset(ds.id);
      setDatasets((prev) => prev.filter((item) => item.id !== ds.id));
    } catch (err) {
      setListError(
        err instanceof Error ? err.message : "Failed to delete dataset."
      );
    } finally {
      setActionBusyId(null);
    }
  }

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />

      <main className="mx-auto w-full max-w-6xl flex-1 space-y-6 p-4 sm:p-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Datasets
          </h1>
          <p className="text-sm text-slate-600">
            Upload CSV or XLSX files (max 50 MB) and manage immutable dataset
            versions.
          </p>
        </div>

        {/* Upload Dropzone */}
        <Card>
          <CardHeader>
            <CardTitle>Upload a dataset</CardTitle>
            <CardDescription>
              Supported formats: .csv and .xlsx up to 50 MB. Files are validated
              and stored immutably.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {uploadError && <Alert variant="destructive">{uploadError}</Alert>}
            {uploadSuccess && <Alert variant="success">{uploadSuccess}</Alert>}

            <div className="max-w-sm space-y-1.5">
              <label
                htmlFor="dataset-name"
                className="text-xs font-medium text-slate-600"
              >
                Dataset name (optional — defaults to filename)
              </label>
              <Input
                id="dataset-name"
                placeholder="e.g. Q4 Retail Sales"
                value={customName}
                onChange={(e) => setCustomName(e.target.value)}
                disabled={uploading}
              />
            </div>

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={handleDrop}
              onClick={() => !uploading && fileInputRef.current?.click()}
              className={`flex flex-col items-center justify-center rounded-lg border-2 border-dashed p-8 text-center transition-colors cursor-pointer ${
                dragActive
                  ? "border-slate-900 bg-slate-100"
                  : "border-slate-300 bg-slate-50 hover:border-slate-400"
              } ${uploading ? "opacity-60 pointer-events-none" : ""}`}
            >
              <UploadCloud className="mb-3 h-9 w-9 text-slate-500" />
              <p className="text-sm font-medium text-slate-800">
                {uploading
                  ? "Validating and uploading..."
                  : "Drag and drop your CSV or XLSX file here, or click to browse"}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Maximum file size: 50 MB
              </p>
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv,.xlsx"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) void handleFileUpload(file);
                }}
              />
            </div>
          </CardContent>
        </Card>

        {/* Dataset List */}
        <Card>
          <CardHeader>
            <CardTitle>Your datasets</CardTitle>
            <CardDescription>
              Click any dataset to inspect its schema, versions, and 100-row
              preview.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {listError && <Alert variant="destructive">{listError}</Alert>}

            {loading ? (
              <p className="py-6 text-center text-sm text-slate-500">
                Loading datasets...
              </p>
            ) : datasets.length === 0 ? (
              <p className="py-6 text-center text-sm text-slate-500">
                No datasets yet. Upload a CSV or XLSX file above to get started.
              </p>
            ) : (
              <div className="divide-y divide-slate-200 rounded-md border border-slate-200">
                {datasets.map((ds) => {
                  const isEditing = editingId === ds.id;
                  const isBusy = actionBusyId === ds.id;
                  const latest = ds.latest_version;

                  return (
                    <div
                      key={ds.id}
                      className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="flex items-start gap-3 min-w-0 flex-1">
                        <FileSpreadsheet className="mt-0.5 h-5 w-5 shrink-0 text-slate-500" />
                        <div className="min-w-0 flex-1">
                          {isEditing ? (
                            <div className="flex items-center gap-2 max-w-sm">
                              <Input
                                value={editingName}
                                onChange={(e) => setEditingName(e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === "Enter") {
                                    void handleRenameSubmit(ds.id);
                                  } else if (e.key === "Escape") {
                                    setEditingId(null);
                                  }
                                }}
                                autoFocus
                                disabled={isBusy}
                              />
                              <Button
                                size="icon"
                                variant="default"
                                onClick={() => void handleRenameSubmit(ds.id)}
                                disabled={isBusy}
                                title="Save name"
                              >
                                <Check className="h-4 w-4" />
                              </Button>
                              <Button
                                size="icon"
                                variant="ghost"
                                onClick={() => setEditingId(null)}
                                disabled={isBusy}
                                title="Cancel"
                              >
                                <X className="h-4 w-4" />
                              </Button>
                            </div>
                          ) : (
                            <Link
                              href={`/datasets/${ds.id}`}
                              className="block truncate font-medium text-slate-900 hover:underline"
                            >
                              {ds.name}
                            </Link>
                          )}

                          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                            {latest && (
                              <>
                                <Badge variant="secondary">
                                  v{latest.version_no}
                                </Badge>
                                <span>
                                  {latest.row_count.toLocaleString()} rows
                                </span>
                                <span>•</span>
                                <span>{latest.column_count} columns</span>
                                <span>•</span>
                              </>
                            )}
                            <span>
                              Created{" "}
                              {new Date(ds.created_at).toLocaleDateString()}
                            </span>
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-2 shrink-0">
                        <Link href={`/datasets/${ds.id}`}>
                          <Button variant="outline" size="sm">
                            Open
                          </Button>
                        </Link>
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => {
                            setEditingId(ds.id);
                            setEditingName(ds.name);
                          }}
                          disabled={isBusy}
                          title="Rename dataset"
                        >
                          <Pencil className="h-4 w-4" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => void handleDelete(ds)}
                          disabled={isBusy}
                          title="Delete dataset"
                          className="text-red-600 hover:bg-red-50 hover:text-red-700"
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>
      </main>
    </div>
  );
}
