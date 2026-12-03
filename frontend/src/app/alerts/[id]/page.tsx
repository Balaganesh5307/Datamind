"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { ArrowLeft, Check, Info, XCircle } from "lucide-react";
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
  getAlertDetail,
  updateAlertStatus,
  type AlertDetailResponse,
  type SeriesBucket,
} from "@/lib/api";

const ReactECharts = dynamic(() => import("echarts-for-react"), { ssr: false });

function AlertSeriesChart({
  series,
  anomalousStart,
  metricName,
}: {
  series: SeriesBucket[];
  anomalousStart: string;
  metricName: string;
}) {
  if (!series || series.length === 0) return null;

  const xData = series.map((b) => b.period_start);
  const yData = series.map((b) => ({
    value: b.value,
    itemStyle:
      b.period_start === anomalousStart
        ? { color: "#dc2626", borderWidth: 3 }
        : { color: "#0f172a" },
    symbolSize: b.period_start === anomalousStart ? 11 : 6,
  }));

  const option = {
    tooltip: { trigger: "axis" },
    grid: { left: 60, right: 24, top: 24, bottom: 40 },
    xAxis: { type: "category", data: xData },
    yAxis: { type: "value", name: metricName },
    series: [
      {
        name: metricName,
        type: "line",
        data: yData,
        lineStyle: { color: "#334155" },
      },
    ],
  };

  return (
    <div className="rounded-md border border-slate-200 bg-white p-3">
      <ReactECharts option={option} style={{ height: 260, width: "100%" }} />
    </div>
  );
}

function AlertDetailContent() {
  const params = useParams<{ id: string }>();
  const alertId = params.id;

  const [detail, setDetail] = useState<AlertDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [updating, setUpdating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getAlertDetail(alertId);
      setDetail(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load alert detail."
      );
    } finally {
      setLoading(false);
    }
  }, [alertId]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  async function handleStatusChange(newStatus: "read" | "dismissed") {
    setUpdating(true);
    setError(null);
    try {
      const updated = await updateAlertStatus(alertId, newStatus);
      setDetail((prev) => (prev ? { ...prev, alert: updated } : prev));
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to update alert status."
      );
    } finally {
      setUpdating(false);
    }
  }

  const run = detail?.investigation_run ?? null;
  const invHeadline = run?.result_json?.investigation?.headline;

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />

      <main className="mx-auto w-full max-w-5xl flex-1 space-y-6 p-4 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link href="/alerts">
            <Button variant="outline" size="sm">
              <ArrowLeft className="h-4 w-4" />
              <span>All Alerts</span>
            </Button>
          </Link>

          {detail && (
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={updating || detail.alert.status === "read"}
                onClick={() => void handleStatusChange("read")}
              >
                <Check className="h-4 w-4" />
                <span>Mark Read</span>
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={updating || detail.alert.status === "dismissed"}
                onClick={() => void handleStatusChange("dismissed")}
              >
                <XCircle className="h-4 w-4" />
                <span>Dismiss</span>
              </Button>
            </div>
          )}
        </div>

        <Alert className="flex items-center gap-2.5 bg-slate-100 border-slate-300 text-slate-700">
          <Info className="h-4 w-4 shrink-0" />
          <span className="text-xs">
            Anomalies are statistical flags for review, not proven problems.
          </span>
        </Alert>

        {error && <Alert variant="destructive">{error}</Alert>}

        {loading && !detail ? (
          <Card>
            <CardContent className="py-12 text-center text-sm text-slate-500">
              Loading alert...
            </CardContent>
          </Card>
        ) : detail ? (
          <>
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle className="text-lg">
                    {detail.dataset?.name || "Dataset"} —{" "}
                    {detail.metric?.name || "Metric"}
                  </CardTitle>
                  <div className="flex items-center gap-2">
                    <Badge variant="outline" className="capitalize">
                      {detail.alert.direction}
                    </Badge>
                    <Badge variant="secondary" className="capitalize">
                      {detail.alert.status}
                    </Badge>
                  </div>
                </div>
                <CardDescription>
                  Period: {detail.alert.period_start} to{" "}
                  {detail.alert.period_end} •{" "}
                  {new Date(detail.alert.created_at).toLocaleString()}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <Alert variant="destructive">{detail.alert.message}</Alert>

                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs">
                  <div>
                    <span className="text-slate-500 block">Observed</span>
                    <span className="font-semibold text-slate-900">
                      {detail.alert.observed}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Expected</span>
                    <span className="font-semibold text-slate-900">
                      {detail.alert.expected}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Robust Z</span>
                    <span className="font-semibold text-slate-900">
                      {detail.alert.robust_z ?? "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">% Change</span>
                    <span className="font-semibold text-slate-900">
                      {detail.alert.pct_change !== null
                        ? `${detail.alert.pct_change}%`
                        : "N/A"}
                    </span>
                  </div>
                </div>

                {detail.series.length > 0 && (
                  <AlertSeriesChart
                    series={detail.series}
                    anomalousStart={detail.alert.period_start}
                    metricName={detail.metric?.name || "Metric"}
                  />
                )}
              </CardContent>
            </Card>

            {run ? (
              <Card>
                <CardHeader>
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle className="text-base">
                      Linked Root-Cause Investigation
                    </CardTitle>
                    <VerificationBadge status={run.verification_status} />
                  </div>
                  <CardDescription>{run.question}</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {invHeadline && (
                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs">
                      <div>
                        <span className="text-slate-500 block">Previous</span>
                        <span className="font-semibold">
                          {invHeadline.previous_value ?? "—"}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-500 block">Current</span>
                        <span className="font-semibold">
                          {invHeadline.current_value ?? "—"}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-500 block">Total Delta</span>
                        <span className="font-semibold">
                          {invHeadline.total_delta ?? "—"}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-500 block">Filtered Rows</span>
                        <span className="font-semibold">
                          {invHeadline.previous_row_count} →{" "}
                          {invHeadline.current_row_count} (
                          {invHeadline.filtered_row_set_direction})
                        </span>
                      </div>
                    </div>
                  )}

                  {run.answer_text && (
                    <p className="text-sm text-slate-800 whitespace-pre-wrap">
                      {run.answer_text}
                    </p>
                  )}

                  {run.result_json?.chart &&
                    run.result_json.chart.type !== "none" && (
                      <AnalystChart
                        chart={run.result_json.chart}
                        rows={run.result_json.rows}
                      />
                    )}

                  <VerificationPanel run={run} />
                </CardContent>
              </Card>
            ) : detail.metric &&
              detail.metric.definition_json.aggregation !== "sum" &&
              detail.metric.definition_json.aggregation !== "count" ? (
              <Alert>
                Root-cause investigation is not available for{" "}
                {detail.metric.definition_json.aggregation} metrics.
              </Alert>
            ) : null}
          </>
        ) : null}
      </main>
    </div>
  );
}

export default function AlertDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">
          Loading alert...
        </div>
      }
    >
      <AlertDetailContent />
    </Suspense>
  );
}
