"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Pencil, Play, Trash2 } from "lucide-react";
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
  createMonitor,
  deleteMonitor,
  listMetrics,
  listMonitors,
  runMonitorNow,
  updateMonitor,
  type AlertItem,
  type DetectionDetail,
  type MetricDefinition,
  type MonitorItem,
  type SchemaColumn,
} from "@/lib/api";

export function MonitorsTab({
  datasetId,
  schema,
}: {
  datasetId: string;
  schema: SchemaColumn[];
}) {
  const [monitors, setMonitors] = useState<MonitorItem[]>([]);
  const [metrics, setMetrics] = useState<MetricDefinition[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Create / Edit form
  const [editingId, setEditingId] = useState<string | null>(null);
  const [metricId, setMetricId] = useState("");
  const [dateColumn, setDateColumn] = useState(schema[0]?.name ?? "");
  const [granularity, setGranularity] = useState<"day" | "week" | "month">("month");
  const [windowPeriods, setWindowPeriods] = useState(8);
  const [zThreshold, setZThreshold] = useState(3.5);
  const [minPctChange, setMinPctChange] = useState(10);

  // Run-now detail state
  const [runningId, setRunningId] = useState<string | null>(null);
  const [lastRunResult, setLastRunResult] = useState<{
    monitorName: string;
    detection: DetectionDetail;
    alert: AlertItem | null;
  } | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [mons, mets] = await Promise.all([
        listMonitors(datasetId),
        listMetrics(datasetId),
      ]);
      setMonitors(mons);
      setMetrics(mets);
      if (mets.length > 0 && !metricId) {
        setMetricId(mets[0].id);
        if (mets[0].definition_json.date_column) {
          setDateColumn(mets[0].definition_json.date_column);
        }
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load monitors."
      );
    } finally {
      setLoading(false);
    }
  }, [datasetId, metricId]);

  useEffect(() => {
    let active = true;
    Promise.all([listMonitors(datasetId), listMetrics(datasetId)])
      .then(([mons, mets]) => {
        if (!active) return;
        setMonitors(mons);
        setMetrics(mets);
        if (mets.length > 0) {
          setMetricId((prev) => prev || mets[0].id);
          if (mets[0].definition_json.date_column) {
            setDateColumn((prev) => prev || mets[0].definition_json.date_column || "");
          }
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load monitors.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [datasetId]);

  function resetForm() {
    setEditingId(null);
    setGranularity("month");
    setWindowPeriods(8);
    setZThreshold(3.5);
    setMinPctChange(10);
  }

  function startEdit(m: MonitorItem) {
    setEditingId(m.id);
    setMetricId(m.metric_id);
    setDateColumn(m.date_column);
    setGranularity(m.granularity);
    setWindowPeriods(m.window_periods);
    setZThreshold(m.z_threshold);
    setMinPctChange(m.min_pct_change);
    setError(null);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);

    if (!metricId) {
      setError("Create a saved metric in the Business Context tab first.");
      return;
    }

    setSaving(true);
    try {
      if (editingId) {
        await updateMonitor(datasetId, editingId, {
          date_column: dateColumn,
          granularity,
          window_periods: Number(windowPeriods),
          z_threshold: Number(zThreshold),
          min_pct_change: Number(minPctChange),
        });
      } else {
        await createMonitor(datasetId, {
          metric_id: metricId,
          date_column: dateColumn,
          granularity,
          window_periods: Number(windowPeriods),
          z_threshold: Number(zThreshold),
          min_pct_change: Number(minPctChange),
          enabled: true,
        });
      }
      resetForm();
      await loadData();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to save monitor."
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleEnabled(m: MonitorItem) {
    setError(null);
    try {
      await updateMonitor(datasetId, m.id, { enabled: !m.enabled });
      await loadData();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to toggle monitor."
      );
    }
  }

  async function handleDelete(m: MonitorItem) {
    if (!window.confirm(`Delete monitor for "${m.metric_name || m.metric_id}"?`)) {
      return;
    }
    setError(null);
    try {
      await deleteMonitor(datasetId, m.id);
      if (editingId === m.id) resetForm();
      await loadData();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to delete monitor."
      );
    }
  }

  async function handleRunNow(m: MonitorItem) {
    setRunningId(m.id);
    setError(null);
    try {
      const res = await runMonitorNow(m.id);
      setLastRunResult({
        monitorName: `${m.metric_name || "Metric"} (${m.granularity})`,
        detection: res.detection,
        alert: res.alert,
      });
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to run monitor."
      );
    } finally {
      setRunningId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Create / Edit Monitor */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              {editingId ? "Edit Metric Monitor" : "Create Metric Monitor"}
            </CardTitle>
            <CardDescription>
              Monitors evaluate saved business metrics on upload or manual run.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              {error && <Alert variant="destructive">{error}</Alert>}

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-700">
                  Saved Metric
                </label>
                <select
                  value={metricId}
                  onChange={(e) => setMetricId(e.target.value)}
                  disabled={Boolean(editingId) || metrics.length === 0}
                  className="flex h-9 w-full rounded-md border border-slate-300 bg-white px-3 text-sm"
                >
                  {metrics.length === 0 ? (
                    <option value="">No saved metrics (create one in Business Context)</option>
                  ) : (
                    metrics.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name} ({m.definition_json.aggregation})
                      </option>
                    ))
                  )}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700">
                    Date Column
                  </label>
                  <select
                    value={dateColumn}
                    onChange={(e) => setDateColumn(e.target.value)}
                    className="flex h-9 w-full rounded-md border border-slate-300 bg-white px-3 text-sm"
                  >
                    {schema.map((col) => (
                      <option key={col.name} value={col.name}>
                        {col.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700">
                    Granularity
                  </label>
                  <select
                    value={granularity}
                    onChange={(e) =>
                      setGranularity(e.target.value as "day" | "week" | "month")
                    }
                    className="flex h-9 w-full rounded-md border border-slate-300 bg-white px-3 text-sm"
                  >
                    <option value="day">day</option>
                    <option value="week">week</option>
                    <option value="month">month</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700">
                    Window (default 8)
                  </label>
                  <Input
                    type="number"
                    min={2}
                    max={100}
                    value={windowPeriods}
                    onChange={(e) => setWindowPeriods(Number(e.target.value))}
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700">
                    Z-threshold (default 3.5)
                  </label>
                  <Input
                    type="number"
                    step="0.1"
                    min={0.1}
                    value={zThreshold}
                    onChange={(e) => setZThreshold(Number(e.target.value))}
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700">
                    Min % (default 10)
                  </label>
                  <Input
                    type="number"
                    step="0.5"
                    min={0}
                    value={minPctChange}
                    onChange={(e) => setMinPctChange(Number(e.target.value))}
                  />
                </div>
              </div>

              <div className="flex items-center gap-2">
                <Button type="submit" disabled={saving || metrics.length === 0}>
                  {saving
                    ? "Saving..."
                    : editingId
                    ? "Update Monitor"
                    : "Create Monitor"}
                </Button>
                {editingId && (
                  <Button type="button" variant="outline" onClick={resetForm}>
                    Cancel
                  </Button>
                )}
              </div>
            </form>
          </CardContent>
        </Card>

        {/* Monitors List */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Configured Monitors ({monitors.length})
            </CardTitle>
            <CardDescription>
              Toggle enabled state or click Run now to evaluate the latest version
            </CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <p className="py-8 text-center text-sm text-slate-500">
                Loading monitors...
              </p>
            ) : monitors.length === 0 ? (
              <p className="py-8 text-center text-sm text-slate-500">
                No monitors configured yet.
              </p>
            ) : (
              <div className="divide-y divide-slate-200 rounded-md border border-slate-200">
                {monitors.map((m) => (
                  <div
                    key={m.id}
                    className="p-3.5 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-sm text-slate-900">
                          {m.metric_name || "Metric"}
                        </span>
                        <Badge variant="secondary">{m.granularity}</Badge>
                        <Badge variant={m.enabled ? "default" : "outline"}>
                          {m.enabled ? "Enabled" : "Disabled"}
                        </Badge>
                      </div>
                      <p className="text-xs text-slate-500">
                        Date: {m.date_column} • Window: {m.window_periods} •
                        Z ≥ {m.z_threshold} • Min Δ ≥ {m.min_pct_change}%
                      </p>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => void handleRunNow(m)}
                        disabled={runningId === m.id}
                      >
                        <Play className="h-3.5 w-3.5" />
                        <span>{runningId === m.id ? "Running..." : "Run now"}</span>
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => void handleToggleEnabled(m)}
                      >
                        {m.enabled ? "Disable" : "Enable"}
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => startEdit(m)}
                        title="Edit monitor"
                      >
                        <Pencil className="h-4 w-4" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => void handleDelete(m)}
                        title="Delete monitor"
                        className="text-red-600 hover:bg-red-50 hover:text-red-700"
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Latest Manual Run Detection Detail */}
      {lastRunResult && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="text-base">
                Detection Detail — {lastRunResult.monitorName}
              </CardTitle>
              <Badge
                variant={
                  lastRunResult.detection.status === "alert"
                    ? "destructive" as never
                    : "secondary"
                }
                className={
                  lastRunResult.detection.status === "alert"
                    ? "bg-red-600 text-white"
                    : ""
                }
              >
                {lastRunResult.detection.status}
              </Badge>
            </div>
            {lastRunResult.detection.partial_skipped && (
              <CardDescription>
                Partial trailing period skipped:{" "}
                {lastRunResult.detection.partial_skipped.period_start} to{" "}
                {lastRunResult.detection.partial_skipped.period_end}
              </CardDescription>
            )}
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 rounded-md border border-slate-200 bg-slate-50 p-3">
              <div>
                <span className="text-slate-500 block">Observed</span>
                <span className="font-semibold text-slate-900">
                  {lastRunResult.detection.observed ?? "—"}
                </span>
              </div>
              <div>
                <span className="text-slate-500 block">Expected (Median)</span>
                <span className="font-semibold text-slate-900">
                  {lastRunResult.detection.expected ?? "—"}
                </span>
              </div>
              <div>
                <span className="text-slate-500 block">Robust Z</span>
                <span className="font-semibold text-slate-900">
                  {lastRunResult.detection.robust_z ?? "—"}
                </span>
              </div>
              <div>
                <span className="text-slate-500 block">% Change</span>
                <span className="font-semibold text-slate-900">
                  {lastRunResult.detection.pct_change !== null
                    ? `${lastRunResult.detection.pct_change}%`
                    : "N/A"}
                </span>
              </div>
            </div>

            <div className="space-y-1">
              <p className="font-semibold text-slate-800">Rules Applied:</p>
              <ul className="list-disc pl-5 space-y-0.5 text-slate-600">
                {lastRunResult.detection.rules_applied.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
            </div>

            {lastRunResult.alert && (
              <Alert variant="destructive" className="flex items-center justify-between">
                <span>{lastRunResult.alert.message}</span>
                <Link href={`/alerts/${lastRunResult.alert.id}`}>
                  <Button size="sm" variant="outline">
                    View Alert
                  </Button>
                </Link>
              </Alert>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
