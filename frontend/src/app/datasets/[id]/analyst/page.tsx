"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import {
  ArrowLeft,
  ChevronDown,
  ChevronRight,
  History,
  Send,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { AnalystChart } from "@/components/AnalystChart";
import { InvestigatePanel } from "@/components/InvestigatePanel";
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
  askConversationQuestion,
  createConversation,
  type AnalysisRun,
  type DatasetVersion,
} from "@/lib/api";

function RunCard({ run }: { run: AnalysisRun }) {
  const [sqlOpen, setSqlOpen] = useState(false);
  const result = run.result_json;
  const previewRows = result ? result.rows.slice(0, 50) : [];
  const showTruncatedNotice = Boolean(
    result && (result.truncated || result.rows.length > 50)
  );

  return (
    <div className="space-y-3">
      {/* User Question */}
      <div className="flex justify-end">
        <div className="max-w-2xl rounded-lg bg-slate-900 px-4 py-2.5 text-sm text-white">
          {run.question}
        </div>
      </div>

      {/* Assistant Answer */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-slate-700" />
              <CardTitle className="text-sm font-semibold">
                AI Analyst
              </CardTitle>
              <VerificationBadge status={run.verification_status} />
            </div>
            {run.duration_ms !== null && (
              <Badge variant="outline">{run.duration_ms} ms</Badge>
            )}
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {run.error ? (
            <Alert variant="destructive">
              <p className="font-medium">Could not complete query</p>
              <p className="mt-1 text-xs">{run.answer_text || run.error}</p>
            </Alert>
          ) : (
            <p className="text-sm text-slate-800 whitespace-pre-wrap leading-relaxed">
              {run.answer_text}
            </p>
          )}

          {/* Investigation Headline Summary (Phase 5) */}
          {result?.investigation?.headline && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs">
              <div>
                <span className="text-slate-500 block">Previous</span>
                <span className="font-semibold text-slate-900">
                  {result.investigation.headline.previous_value ?? "—"}
                </span>
              </div>
              <div>
                <span className="text-slate-500 block">Current</span>
                <span className="font-semibold text-slate-900">
                  {result.investigation.headline.current_value ?? "—"}
                </span>
              </div>
              <div>
                <span className="text-slate-500 block">Total Delta</span>
                <span className="font-semibold text-slate-900">
                  {result.investigation.headline.total_delta ?? "—"}
                  {result.investigation.headline.pct_change !== null
                    ? ` (${result.investigation.headline.pct_change}%)`
                    : ""}
                </span>
              </div>
              <div>
                <span className="text-slate-500 block">Filtered Rows</span>
                <span className="font-semibold text-slate-900">
                  {result.investigation.headline.previous_row_count} →{" "}
                  {result.investigation.headline.current_row_count} (
                  {result.investigation.headline.filtered_row_set_direction})
                </span>
              </div>
            </div>
          )}

          {/* Verification, Evidence & Uncertainty */}
          <VerificationPanel run={run} />

          {/* Collapsible SQL Block */}
          {run.generated_sql && (
            <div className="rounded-md border border-slate-200 bg-slate-50">
              <button
                type="button"
                onClick={() => setSqlOpen((prev) => !prev)}
                className="flex w-full items-center justify-between px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-100 cursor-pointer"
              >
                <span className="flex items-center gap-1.5">
                  {sqlOpen ? (
                    <ChevronDown className="h-3.5 w-3.5" />
                  ) : (
                    <ChevronRight className="h-3.5 w-3.5" />
                  )}
                  Generated SQL
                </span>
                <span className="text-[11px] text-slate-500">
                  {sqlOpen ? "Hide" : "Show"}
                </span>
              </button>
              {sqlOpen && (
                <pre className="overflow-x-auto border-t border-slate-200 bg-slate-900 p-3 text-xs text-slate-100 font-mono">
                  <code>{run.generated_sql}</code>
                </pre>
              )}
            </div>
          )}

          {/* Chart */}
          {result?.chart && result.chart.type !== "none" && (
            <AnalystChart chart={result.chart} rows={result.rows} />
          )}

          {/* Result Table (first 50 rows) */}
          {result && result.columns.length > 0 && (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>
                  Showing {previewRows.length} of {result.row_count} returned
                  row(s)
                </span>
                {showTruncatedNotice && (
                  <Badge variant="secondary">
                    Truncated (displaying first 50 rows
                    {result.truncated ? ", query capped at 10,000 rows" : ""})
                  </Badge>
                )}
              </div>
              <div className="max-h-80 overflow-auto rounded-md border border-slate-200">
                <Table>
                  <TableHeader className="sticky top-0 bg-slate-100">
                    <TableRow>
                      {result.columns.map((col) => (
                        <TableHead key={col}>{col}</TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {previewRows.length === 0 ? (
                      <TableRow>
                        <TableCell
                          colSpan={result.columns.length}
                          className="text-center text-slate-500 py-4"
                        >
                          Query returned 0 rows.
                        </TableCell>
                      </TableRow>
                    ) : (
                      previewRows.map((row, rIdx) => (
                        <TableRow key={rIdx}>
                          {result.columns.map((col) => {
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
                      ))
                    )}
                  </TableBody>
                </Table>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function AnalystContent() {
  const params = useParams<{ id: string }>();
  const datasetId = params.id;

  const [conversationId, setConversationId] = useState<string | null>(null);
  const [datasetName, setDatasetName] = useState<string>("Dataset");
  const [version, setVersion] = useState<DatasetVersion | null>(null);
  const [dateBounds, setDateBounds] = useState<Record<string, string>>({});
  const [runs, setRuns] = useState<AnalysisRun[]>([]);
  const [question, setQuestion] = useState("");
  const [initializing, setInitializing] = useState(true);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function init() {
      setInitializing(true);
      setError(null);
      try {
        const res = await createConversation(datasetId);
        if (!active) return;
        setConversationId(res.conversation.id);
        setDatasetName(res.dataset.name);
        setVersion(res.version);
        setDateBounds(res.date_bounds || {});
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof Error
            ? err.message
            : "Failed to initialize AI Analyst conversation."
        );
      } finally {
        if (active) setInitializing(false);
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, [datasetId]);

  async function handleAsk(e: FormEvent) {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || !conversationId || asking) return;

    setAsking(true);
    setError(null);
    try {
      const run = await askConversationQuestion(conversationId, trimmed);
      setRuns((prev) => [...prev, run]);
      setQuestion("");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to run analysis question."
      );
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />

      <main className="mx-auto w-full max-w-5xl flex-1 flex flex-col gap-4 p-4 sm:p-6">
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
                AI Analyst — {datasetName}
              </h1>
              {version && (
                <p className="text-xs text-slate-500">
                  Version {version.version_no} •{" "}
                  {version.row_count.toLocaleString()} rows •{" "}
                  {version.column_count} columns
                </p>
              )}
            </div>
          </div>

          <Link href={`/datasets/${datasetId}/history`}>
            <Button variant="outline" size="sm">
              <History className="h-4 w-4" />
              <span>Audit History</span>
            </Button>
          </Link>
        </div>

        {/* Privacy Notice (NFR-4) */}
        <Alert className="flex items-center gap-2.5 bg-slate-100 border-slate-300 text-slate-700">
          <ShieldCheck className="h-4 w-4 shrink-0 text-slate-700" />
          <span className="text-xs">
            Only the column names and 5 sample rows are sent to the AI model;
            your full data never leaves the server.
          </span>
        </Alert>

        {error && <Alert variant="destructive">{error}</Alert>}

        {!initializing && version && (
          <InvestigatePanel
            datasetId={datasetId}
            conversationId={conversationId}
            schema={version.schema_json}
            dateBounds={dateBounds}
            onInvestigationComplete={(run) => setRuns((prev) => [...prev, run])}
          />
        )}

        {initializing ? (
          <Card>
            <CardContent className="py-12 text-center text-sm text-slate-500">
              Starting AI Analyst session...
            </CardContent>
          </Card>
        ) : (
          <>
            <div className="flex-1 space-y-6">
              {runs.length === 0 ? (
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">Ask a question</CardTitle>
                    <CardDescription>
                      Ask in plain English — for example: &ldquo;What is the
                      total sales?&rdquo;, &ldquo;Top 5 products by revenue&rdquo;,
                      or &ldquo;Monthly trend of orders&rdquo;.
                    </CardDescription>
                  </CardHeader>
                </Card>
              ) : (
                runs.map((run) => <RunCard key={run.id} run={run} />)
              )}

              {asking && (
                <Card>
                  <CardContent className="py-6 text-sm text-slate-500">
                    Generating SQL and running query on DuckDB...
                  </CardContent>
                </Card>
              )}
            </div>

            <form
              onSubmit={handleAsk}
              className="sticky bottom-4 flex items-center gap-2 rounded-lg border border-slate-200 bg-white p-2 shadow-sm"
            >
              <Input
                placeholder="Ask a question about this dataset..."
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                disabled={asking || !conversationId}
                className="border-0 shadow-none focus-visible:ring-0"
              />
              <Button
                type="submit"
                disabled={asking || !conversationId || !question.trim()}
              >
                <Send className="h-4 w-4" />
                <span>{asking ? "Running..." : "Ask"}</span>
              </Button>
            </form>
          </>
        )}
      </main>
    </div>
  );
}

export default function DatasetAnalystPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">
          Loading AI Analyst...
        </div>
      }
    >
      <AnalystContent />
    </Suspense>
  );
}
