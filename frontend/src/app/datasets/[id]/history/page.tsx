"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ArrowLeft, Clock, Sparkles } from "lucide-react";
import { AnalystChart } from "@/components/AnalystChart";
import { Navbar } from "@/components/Navbar";
import {
  VerificationBadge,
  VerificationPanel,
} from "@/components/VerificationPanel";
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  getRunDetail,
  listDatasetRuns,
  type AnalysisRun,
} from "@/lib/api";

function AuditHistoryContent() {
  const params = useParams<{ id: string }>();
  const datasetId = params.id;

  const [datasetName, setDatasetName] = useState("Dataset");
  const [runs, setRuns] = useState<AnalysisRun[]>([]);
  const [selectedRun, setSelectedRun] = useState<AnalysisRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingRun, setLoadingRun] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const res = await listDatasetRuns(datasetId);
        if (!active) return;
        setDatasetName(res.dataset.name);
        setRuns(res.runs);
        if (res.runs.length > 0) {
          setSelectedRun(res.runs[0]);
        }
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof Error ? err.message : "Failed to load audit history."
        );
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [datasetId]);

  async function handleSelectRun(runId: string) {
    setLoadingRun(true);
    setError(null);
    try {
      const detail = await getRunDetail(runId);
      setSelectedRun(detail.run);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load stored run."
      );
    } finally {
      setLoadingRun(false);
    }
  }

  const result = selectedRun?.result_json ?? null;
  const previewRows = result ? result.rows.slice(0, 50) : [];

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />

      <main className="mx-auto w-full max-w-6xl flex-1 space-y-6 p-4 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Link href={`/datasets/${datasetId}`}>
              <Button variant="outline" size="sm">
                <ArrowLeft className="h-4 w-4" />
                <span>Back to Dataset</span>
              </Button>
            </Link>
            <div>
              <h1 className="text-xl font-bold tracking-tight text-slate-900">
                Audit History — {datasetName}
              </h1>
              <p className="text-xs text-slate-500">
                Stored analysis runs, SQL, results, evidence, and verification
                reports (read-only)
              </p>
            </div>
          </div>

          <Link href={`/datasets/${datasetId}/analyst`}>
            <Button size="sm">
              <Sparkles className="h-4 w-4" />
              <span>AI Analyst</span>
            </Button>
          </Link>
        </div>

        {error && <Alert variant="destructive">{error}</Alert>}

        {loading ? (
          <Card>
            <CardContent className="py-12 text-center text-sm text-slate-500">
              Loading audit history...
            </CardContent>
          </Card>
        ) : runs.length === 0 ? (
          <Card>
            <CardContent className="py-12 text-center text-sm text-slate-500">
              No analysis runs recorded for this dataset yet.
            </CardContent>
          </Card>
        ) : (
          <div className="grid gap-6 lg:grid-cols-3">
            {/* Run List */}
            <Card className="lg:col-span-1">
              <CardHeader>
                <CardTitle className="text-base">
                  Runs ({runs.length})
                </CardTitle>
                <CardDescription>
                  Click any run to inspect its stored snapshot
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 max-h-[680px] overflow-y-auto">
                {runs.map((r) => {
                  const isSelected = selectedRun?.id === r.id;
                  return (
                    <button
                      key={r.id}
                      type="button"
                      onClick={() => void handleSelectRun(r.id)}
                      className={`w-full rounded-md border p-3 text-left transition-colors cursor-pointer space-y-1.5 ${
                        isSelected
                          ? "border-slate-900 bg-slate-50"
                          : "border-slate-200 bg-white hover:bg-slate-50"
                      }`}
                    >
                      <p className="text-sm font-medium text-slate-900 line-clamp-2">
                        {r.question}
                      </p>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <VerificationBadge status={r.verification_status} />
                        <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                          <Clock className="h-3 w-3" />
                          {new Date(r.created_at).toLocaleString()}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </CardContent>
            </Card>

            {/* Stored Run Snapshot */}
            <div className="lg:col-span-2 space-y-4 min-w-0">
              {loadingRun ? (
                <Card>
                  <CardContent className="py-12 text-center text-sm text-slate-500">
                    Loading stored run...
                  </CardContent>
                </Card>
              ) : selectedRun ? (
                <Card>
                  <CardHeader>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <CardTitle className="text-base">
                        {selectedRun.question}
                      </CardTitle>
                      <div className="flex items-center gap-2">
                        <VerificationBadge
                          status={selectedRun.verification_status}
                        />
                        {selectedRun.duration_ms !== null && (
                          <Badge variant="outline">
                            {selectedRun.duration_ms} ms
                          </Badge>
                        )}
                      </div>
                    </div>
                    <CardDescription>
                      Run ID: <span className="font-mono">{selectedRun.id}</span>{" "}
                      • {new Date(selectedRun.created_at).toLocaleString()}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    {selectedRun.error ? (
                      <Alert variant="destructive">
                        {selectedRun.answer_text || selectedRun.error}
                      </Alert>
                    ) : (
                      <p className="text-sm text-slate-800 whitespace-pre-wrap">
                        {selectedRun.answer_text}
                      </p>
                    )}

                    <VerificationPanel run={selectedRun} />

                    {selectedRun.generated_sql && (
                      <div className="space-y-1">
                        <h5 className="text-xs font-semibold text-slate-700">
                          Stored SQL
                        </h5>
                        <pre className="overflow-x-auto rounded-md bg-slate-900 p-3 text-xs text-slate-100 font-mono">
                          <code>{selectedRun.generated_sql}</code>
                        </pre>
                      </div>
                    )}

                    {result?.chart && result.chart.type !== "none" && (
                      <AnalystChart chart={result.chart} rows={result.rows} />
                    )}

                    {result && result.columns.length > 0 && (
                      <div className="space-y-2">
                        <div className="flex items-center justify-between text-xs text-slate-500">
                          <span>
                            Stored result ({previewRows.length} of{" "}
                            {result.row_count} rows)
                          </span>
                          {(result.truncated || result.rows.length > 50) && (
                            <Badge variant="secondary">
                              Truncated to first 50 rows
                            </Badge>
                          )}
                        </div>
                        <div className="max-h-72 overflow-auto rounded-md border border-slate-200">
                          <Table>
                            <TableHeader className="sticky top-0 bg-slate-100">
                              <TableRow>
                                {result.columns.map((col) => (
                                  <TableHead key={col}>{col}</TableHead>
                                ))}
                              </TableRow>
                            </TableHeader>
                            <TableBody>
                              {previewRows.map((row, idx) => (
                                <TableRow key={idx}>
                                  {result.columns.map((col) => (
                                    <TableCell key={col}>
                                      {row[col] === null ||
                                      row[col] === undefined ? (
                                        <span className="italic text-slate-400">
                                          null
                                        </span>
                                      ) : (
                                        String(row[col])
                                      )}
                                    </TableCell>
                                  ))}
                                </TableRow>
                              ))}
                            </TableBody>
                          </Table>
                        </div>
                      </div>
                    )}
                  </CardContent>
                </Card>
              ) : null}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

export default function AuditHistoryPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">
          Loading audit history...
        </div>
      }
    >
      <AuditHistoryContent />
    </Suspense>
  );
}
