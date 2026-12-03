"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, Check, History, Pencil, Sparkles, Upload, X } from "lucide-react";
import { BusinessContextTab } from "@/components/BusinessContextTab";
import { DataQualityTab } from "@/components/DataQualityTab";
import { MonitorsTab } from "@/components/MonitorsTab";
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
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  getDatasetDetail,
  renameDataset,
  uploadDataset,
  type DatasetDetailResponse,
} from "@/lib/api";

function DatasetDetailContent() {
  const params = useParams<{ id: string }>();
  const datasetId = params.id;

  const [detail, setDetail] = useState<DatasetDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Tabs
  const [activeTab, setActiveTab] = useState<"preview" | "quality" | "context" | "monitors">("preview");

  // Version upload
  const versionInputRef = useRef<HTMLInputElement | null>(null);
  const [uploadingVersion, setUploadingVersion] = useState(false);
  const [versionMessage, setVersionMessage] = useState<string | null>(null);

  // Rename
  const [editingName, setEditingName] = useState(false);
  const [nameDraft, setNameDraft] = useState("");
  const [savingName, setSavingName] = useState(false);

  const loadDetail = useCallback(
    async (versionNo?: number) => {
      setLoading(true);
      setError(null);
      try {
        const data = await getDatasetDetail(datasetId, versionNo);
        setDetail(data);
        setNameDraft(data.dataset.name);
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Failed to load dataset."
        );
      } finally {
        setLoading(false);
      }
    },
    [datasetId]
  );

  useEffect(() => {
    let active = true;
    getDatasetDetail(datasetId)
      .then((data) => {
        if (active) {
          setDetail(data);
          setNameDraft(data.dataset.name);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load dataset.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [datasetId]);

  async function handleNewVersionUpload(file: File) {
    setError(null);
    setVersionMessage(null);
    setUploadingVersion(true);
    try {
      const res = await uploadDataset(file, { datasetId });
      setVersionMessage(
        `Uploaded version v${res.version.version_no} (${res.version.row_count.toLocaleString()} rows).`
      );
      await loadDetail(res.version.version_no);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to upload new version."
      );
    } finally {
      setUploadingVersion(false);
      if (versionInputRef.current) {
        versionInputRef.current.value = "";
      }
    }
  }

  async function handleRename() {
    const trimmed = nameDraft.trim();
    if (!trimmed) {
      setError("Dataset name cannot be empty.");
      return;
    }
    setSavingName(true);
    setError(null);
    try {
      const updated = await renameDataset(datasetId, trimmed);
      setDetail((prev) => (prev ? { ...prev, dataset: updated } : prev));
      setEditingName(false);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to rename dataset."
      );
    } finally {
      setSavingName(false);
    }
  }

  const columns =
    detail?.selected_version.schema_json.map((col) => col.name) ?? [];

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />

      <main className="mx-auto w-full max-w-6xl flex-1 space-y-6 p-4 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link href="/datasets">
              <Button variant="outline" size="sm">
                <ArrowLeft className="h-4 w-4" />
                <span>Datasets</span>
              </Button>
            </Link>

            {detail && !editingName && (
              <div className="flex items-center gap-2">
                <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                  {detail.dataset.name}
                </h1>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => setEditingName(true)}
                  title="Rename dataset"
                >
                  <Pencil className="h-4 w-4" />
                </Button>
              </div>
            )}

            {detail && editingName && (
              <div className="flex items-center gap-2">
                <Input
                  value={nameDraft}
                  onChange={(e) => setNameDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") void handleRename();
                    if (e.key === "Escape") setEditingName(false);
                  }}
                  disabled={savingName}
                  autoFocus
                />
                <Button
                  size="icon"
                  onClick={() => void handleRename()}
                  disabled={savingName}
                >
                  <Check className="h-4 w-4" />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  onClick={() => {
                    setEditingName(false);
                    setNameDraft(detail.dataset.name);
                  }}
                  disabled={savingName}
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>
            )}
          </div>

          {detail && (
            <div className="flex items-center gap-2">
              <Link href={`/datasets/${datasetId}/analyst`}>
                <Button variant="outline">
                  <Sparkles className="h-4 w-4" />
                  <span>AI Analyst</span>
                </Button>
              </Link>
              <Link href={`/datasets/${datasetId}/history`}>
                <Button variant="outline">
                  <History className="h-4 w-4" />
                  <span>Audit History</span>
                </Button>
              </Link>
              <input
                ref={versionInputRef}
                type="file"
                accept=".csv,.xlsx"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) void handleNewVersionUpload(file);
                }}
              />
              <Button
                onClick={() => versionInputRef.current?.click()}
                disabled={uploadingVersion}
              >
                <Upload className="h-4 w-4" />
                <span>
                  {uploadingVersion
                    ? "Uploading..."
                    : "Upload new version"}
                </span>
              </Button>
            </div>
          )}
        </div>

        {error && <Alert variant="destructive">{error}</Alert>}
        {versionMessage && <Alert variant="success">{versionMessage}</Alert>}

        {loading && !detail ? (
          <Card>
            <CardContent className="py-12 text-center text-sm text-slate-500">
              Loading dataset details...
            </CardContent>
          </Card>
        ) : detail ? (
          <>
            {/* Tab Switcher */}
            <div className="flex border-b border-slate-200 gap-2">
              <button
                type="button"
                onClick={() => setActiveTab("preview")}
                className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors cursor-pointer ${
                  activeTab === "preview"
                    ? "border-slate-900 text-slate-900"
                    : "border-transparent text-slate-500 hover:text-slate-700"
                }`}
              >
                Preview &amp; Schema
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("quality")}
                className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors cursor-pointer ${
                  activeTab === "quality"
                    ? "border-slate-900 text-slate-900"
                    : "border-transparent text-slate-500 hover:text-slate-700"
                }`}
              >
                Data Quality
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("context")}
                className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors cursor-pointer ${
                  activeTab === "context"
                    ? "border-slate-900 text-slate-900"
                    : "border-transparent text-slate-500 hover:text-slate-700"
                }`}
              >
                Business Context
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("monitors")}
                className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors cursor-pointer ${
                  activeTab === "monitors"
                    ? "border-slate-900 text-slate-900"
                    : "border-transparent text-slate-500 hover:text-slate-700"
                }`}
              >
                Monitors
              </button>
            </div>

            {activeTab === "quality" ? (
              <DataQualityTab datasetId={datasetId} />
            ) : activeTab === "context" ? (
              <BusinessContextTab
                datasetId={datasetId}
                schema={detail.selected_version.schema_json}
              />
            ) : activeTab === "monitors" ? (
              <MonitorsTab
                datasetId={datasetId}
                schema={detail.selected_version.schema_json}
              />
            ) : (
              <>
                {/* Metadata Summary */}
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Selected Version</CardDescription>
                  <CardTitle className="text-2xl">
                    v{detail.selected_version.version_no}
                  </CardTitle>
                </CardHeader>
              </Card>
              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Rows</CardDescription>
                  <CardTitle className="text-2xl">
                    {detail.selected_version.row_count.toLocaleString()}
                  </CardTitle>
                </CardHeader>
              </Card>
              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Columns</CardDescription>
                  <CardTitle className="text-2xl">
                    {detail.selected_version.column_count}
                  </CardTitle>
                </CardHeader>
              </Card>
              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Total Versions</CardDescription>
                  <CardTitle className="text-2xl">
                    {detail.versions.length}
                  </CardTitle>
                </CardHeader>
              </Card>
            </div>

            <div className="grid gap-6 lg:grid-cols-4">
              {/* Versions List */}
              <Card className="lg:col-span-1">
                <CardHeader>
                  <CardTitle className="text-base">Versions</CardTitle>
                  <CardDescription>
                    Immutable snapshots of this dataset
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-2">
                  {detail.versions.map((ver) => {
                    const isSelected =
                      ver.version_no === detail.selected_version.version_no;
                    return (
                      <button
                        key={ver.id}
                        type="button"
                        onClick={() => void loadDetail(ver.version_no)}
                        className={`w-full rounded-md border p-3 text-left transition-colors cursor-pointer ${
                          isSelected
                            ? "border-slate-900 bg-slate-900 text-white"
                            : "border-slate-200 bg-white hover:bg-slate-50 text-slate-900"
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-medium">
                            Version {ver.version_no}
                          </span>
                          <span
                            className={`text-xs ${
                              isSelected ? "text-slate-300" : "text-slate-500"
                            }`}
                          >
                            {ver.row_count.toLocaleString()} rows
                          </span>
                        </div>
                        <p
                          className={`mt-1 text-xs ${
                            isSelected ? "text-slate-300" : "text-slate-500"
                          }`}
                        >
                          {new Date(ver.created_at).toLocaleString()}
                        </p>
                      </button>
                    );
                  })}
                </CardContent>
              </Card>

              {/* Schema & 100-row Preview */}
              <div className="space-y-6 lg:col-span-3 min-w-0">
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">Schema</CardTitle>
                    <CardDescription>
                      Column names and inferred data types for v
                      {detail.selected_version.version_no}
                    </CardDescription>
                  </CardHeader>
                  <CardContent>
                    <div className="flex flex-wrap gap-2">
                      {detail.selected_version.schema_json.map((col) => (
                        <div
                          key={col.name}
                          className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs"
                        >
                          <span className="font-medium text-slate-900">
                            {col.name}
                          </span>
                          <Badge variant="outline">{col.dtype}</Badge>
                        </div>
                      ))}
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">
                      Data Preview (first {detail.preview_rows.length} rows)
                    </CardTitle>
                    <CardDescription>
                      Showing up to 100 rows from v
                      {detail.selected_version.version_no}
                    </CardDescription>
                  </CardHeader>
                  <CardContent>
                    <div className="max-h-[520px] overflow-auto rounded-md border border-slate-200">
                      <Table>
                        <TableHeader className="sticky top-0 bg-slate-100 z-10">
                          <TableRow>
                            <TableHead className="w-12 text-slate-400">
                              #
                            </TableHead>
                            {columns.map((col) => (
                              <TableHead key={col}>{col}</TableHead>
                            ))}
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {detail.preview_rows.map((row, idx) => (
                            <TableRow key={idx}>
                              <TableCell className="text-xs text-slate-400">
                                {idx + 1}
                              </TableCell>
                              {columns.map((col) => {
                                const val = row[col];
                                return (
                                  <TableCell key={col}>
                                    {val === null || val === undefined ? (
                                      <span className="italic text-slate-400">
                                        null
                                      </span>
                                    ) : (
                                      String(val)
                                    )}
                                  </TableCell>
                                );
                              })}
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  </CardContent>
                </Card>
              </div>
            </div>
              </>
            )}
          </>
        ) : null}
      </main>
    </div>
  );
}

export default function DatasetDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">
          Loading dataset...
        </div>
      }
    >
      <DatasetDetailContent />
    </Suspense>
  );
}
