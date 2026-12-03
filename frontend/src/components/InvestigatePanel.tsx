"use client";

import { useEffect, useState, type FormEvent } from "react";
import { ChevronDown, ChevronRight, Search } from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  investigateDatasetChange,
  listMetrics,
  type AnalysisRun,
  type MetricDefinition,
  type MetricDefinitionJson,
  type SchemaColumn,
} from "@/lib/api";

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

function monthRange(year: number, monthZeroIdx: number): { start: string; end: string } {
  const d = new Date(Date.UTC(year, monthZeroIdx + 1, 0));
  const y = d.getUTCFullYear();
  const m = d.getUTCMonth() + 1;
  const lastDay = d.getUTCDate();
  return {
    start: `${y}-${pad2(m)}-01`,
    end: `${y}-${pad2(m)}-${pad2(lastDay)}`,
  };
}

function computeDefaultPeriods(maxDateStr: string | undefined): {
  currentStart: string;
  currentEnd: string;
  previousStart: string;
  previousEnd: string;
} {
  if (!maxDateStr || !/^\d{4}-\d{2}-\d{2}$/.test(maxDateStr)) {
    return {
      currentStart: "",
      currentEnd: "",
      previousStart: "",
      previousEnd: "",
    };
  }
  const [yStr, mStr, dStr] = maxDateStr.split("-");
  const year = Number(yStr);
  const monthIdx = Number(mStr) - 1;
  const day = Number(dStr);
  const daysInMonth = new Date(Date.UTC(year, monthIdx + 1, 0)).getUTCDate();

  // Last full month vs the month before, anchored on the dataset's own max date
  let currMonthIdx = day === daysInMonth ? monthIdx : monthIdx - 1;
  let currYear = year;
  if (currMonthIdx < 0) {
    currMonthIdx += 12;
    currYear -= 1;
  }

  let prevMonthIdx = currMonthIdx - 1;
  let prevYear = currYear;
  if (prevMonthIdx < 0) {
    prevMonthIdx += 12;
    prevYear -= 1;
  }

  const curr = monthRange(currYear, currMonthIdx);
  const prev = monthRange(prevYear, prevMonthIdx);
  return {
    currentStart: curr.start,
    currentEnd: curr.end,
    previousStart: prev.start,
    previousEnd: prev.end,
  };
}

export function InvestigatePanel({
  datasetId,
  conversationId,
  schema,
  dateBounds,
  onInvestigationComplete,
}: {
  datasetId: string;
  conversationId: string | null;
  schema: SchemaColumn[];
  dateBounds: Record<string, string>;
  onInvestigationComplete: (run: AnalysisRun) => void;
}) {
  const [open, setOpen] = useState(false);
  const [metrics, setMetrics] = useState<MetricDefinition[]>([]);
  const [selectedMetricKey, setSelectedMetricKey] = useState<string>("__custom__");
  const [aggregation, setAggregation] =
    useState<MetricDefinitionJson["aggregation"]>("sum");
  const [column, setColumn] = useState<string>(schema[0]?.name ?? "");

  const dateCols = Object.keys(dateBounds);
  const defaultDateCol = dateCols[0] || schema[0]?.name || "";
  const [dateColumn, setDateColumn] = useState<string>(defaultDateCol);

  const initialPeriods = computeDefaultPeriods(dateBounds[defaultDateCol]);
  const [currentStart, setCurrentStart] = useState(initialPeriods.currentStart);
  const [currentEnd, setCurrentEnd] = useState(initialPeriods.currentEnd);
  const [previousStart, setPreviousStart] = useState(initialPeriods.previousStart);
  const [previousEnd, setPreviousEnd] = useState(initialPeriods.previousEnd);

  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listMetrics(datasetId)
      .then((items) => {
        setMetrics(items);
        const firstAdditive = items.find(
          (m) =>
            m.definition_json.aggregation === "sum" ||
            m.definition_json.aggregation === "count"
        );
        if (firstAdditive) {
          setSelectedMetricKey(firstAdditive.name);
          const dc = firstAdditive.definition_json.date_column;
          if (dc) {
            setDateColumn(dc);
            const p = computeDefaultPeriods(dateBounds[dc]);
            if (p.currentStart) {
              setCurrentStart(p.currentStart);
              setCurrentEnd(p.currentEnd);
              setPreviousStart(p.previousStart);
              setPreviousEnd(p.previousEnd);
            }
          }
        }
      })
      .catch(() => {
        // Ignore if no metrics yet
      });
  }, [datasetId, dateBounds]);

  function handleDateColChange(newCol: string) {
    setDateColumn(newCol);
    const p = computeDefaultPeriods(dateBounds[newCol]);
    if (p.currentStart) {
      setCurrentStart(p.currentStart);
      setCurrentEnd(p.currentEnd);
      setPreviousStart(p.previousStart);
      setPreviousEnd(p.previousEnd);
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);

    if (!dateColumn || !currentStart || !currentEnd || !previousStart || !previousEnd) {
      setError("Please select a date column and fill in both period ranges.");
      return;
    }

    setRunning(true);
    try {
      const isCustom = selectedMetricKey === "__custom__";
      const run = await investigateDatasetChange(datasetId, {
        metric_name: isCustom ? undefined : selectedMetricKey,
        aggregation: isCustom ? aggregation : undefined,
        column: isCustom ? column || null : undefined,
        date_column: dateColumn,
        current_start: currentStart,
        current_end: currentEnd,
        previous_start: previousStart,
        previous_end: previousEnd,
        conversation_id: conversationId ?? undefined,
      });
      onInvestigationComplete(run);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to run investigation."
      );
    } finally {
      setRunning(false);
    }
  }

  return (
    <Card>
      <CardHeader className="py-3">
        <button
          type="button"
          onClick={() => setOpen((prev) => !prev)}
          className="flex w-full items-center justify-between text-left cursor-pointer"
        >
          <span className="flex items-center gap-2">
            {open ? (
              <ChevronDown className="h-4 w-4 text-slate-600" />
            ) : (
              <ChevronRight className="h-4 w-4 text-slate-600" />
            )}
            <Search className="h-4 w-4 text-slate-700" />
            <CardTitle className="text-sm font-semibold">
              Investigate a change (Deterministic Root-Cause Breakdown)
            </CardTitle>
          </span>
          <span className="text-xs text-slate-500">
            {open ? "Hide" : "Expand"}
          </span>
        </button>
      </CardHeader>

      {open && (
        <CardContent className="border-t border-slate-200 pt-4">
          <form onSubmit={handleSubmit} className="space-y-4">
            {error && <Alert variant="destructive">{error}</Alert>}

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="space-y-1">
                <label className="text-xs font-medium text-slate-700">
                  Metric
                </label>
                <select
                  value={selectedMetricKey}
                  onChange={(e) => setSelectedMetricKey(e.target.value)}
                  className="flex h-9 w-full rounded-md border border-slate-300 bg-white px-2 text-xs"
                >
                  {metrics.map((m) => {
                    const isAdditive =
                      m.definition_json.aggregation === "sum" ||
                      m.definition_json.aggregation === "count";
                    return (
                      <option
                        key={m.id}
                        value={m.name}
                        disabled={!isAdditive}
                        title={
                          !isAdditive
                            ? `Root-cause investigation supports sum and count metrics only; this metric uses ${m.definition_json.aggregation}.`
                            : undefined
                        }
                      >
                        {m.name} ({m.definition_json.aggregation})
                        {!isAdditive ? " — unsupported" : ""}
                      </option>
                    );
                  })}
                  <option value="__custom__">Custom (aggregation + column)</option>
                </select>
              </div>

              {selectedMetricKey === "__custom__" && (
                <>
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-slate-700">
                      Aggregation
                    </label>
                    <select
                      value={aggregation}
                      onChange={(e) =>
                        setAggregation(
                          e.target.value as MetricDefinitionJson["aggregation"]
                        )
                      }
                      className="flex h-9 w-full rounded-md border border-slate-300 bg-white px-2 text-xs"
                    >
                      <option value="sum">sum</option>
                      <option value="count">count</option>
                      <option
                        value="count_distinct"
                        disabled
                        title="Root-cause investigation supports sum and count metrics only."
                      >
                        count_distinct (unsupported)
                      </option>
                      <option
                        value="avg"
                        disabled
                        title="Root-cause investigation supports sum and count metrics only."
                      >
                        avg (unsupported)
                      </option>
                      <option
                        value="min"
                        disabled
                        title="Root-cause investigation supports sum and count metrics only."
                      >
                        min (unsupported)
                      </option>
                      <option
                        value="max"
                        disabled
                        title="Root-cause investigation supports sum and count metrics only."
                      >
                        max (unsupported)
                      </option>
                    </select>
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-slate-700">
                      Column
                    </label>
                    <select
                      value={column}
                      onChange={(e) => setColumn(e.target.value)}
                      className="flex h-9 w-full rounded-md border border-slate-300 bg-white px-2 text-xs"
                    >
                      {aggregation === "count" && <option value="">*</option>}
                      {schema.map((col) => (
                        <option key={col.name} value={col.name}>
                          {col.name}
                        </option>
                      ))}
                    </select>
                  </div>
                </>
              )}

              <div className="space-y-1">
                <label className="text-xs font-medium text-slate-700">
                  Date Column
                </label>
                <select
                  value={dateColumn}
                  onChange={(e) => handleDateColChange(e.target.value)}
                  className="flex h-9 w-full rounded-md border border-slate-300 bg-white px-2 text-xs"
                >
                  {schema.map((col) => (
                    <option key={col.name} value={col.name}>
                      {col.name}
                      {dateBounds[col.name] ? ` (max ${dateBounds[col.name]})` : ""}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-md border border-slate-200 p-3 space-y-2 bg-slate-50">
                <p className="text-xs font-semibold text-slate-800">
                  Current Period
                </p>
                <div className="grid grid-cols-2 gap-2">
                  <Input
                    type="date"
                    value={currentStart}
                    onChange={(e) => setCurrentStart(e.target.value)}
                    required
                    className="text-xs"
                  />
                  <Input
                    type="date"
                    value={currentEnd}
                    onChange={(e) => setCurrentEnd(e.target.value)}
                    required
                    className="text-xs"
                  />
                </div>
              </div>

              <div className="rounded-md border border-slate-200 p-3 space-y-2 bg-slate-50">
                <p className="text-xs font-semibold text-slate-800">
                  Previous Period
                </p>
                <div className="grid grid-cols-2 gap-2">
                  <Input
                    type="date"
                    value={previousStart}
                    onChange={(e) => setPreviousStart(e.target.value)}
                    required
                    className="text-xs"
                  />
                  <Input
                    type="date"
                    value={previousEnd}
                    onChange={(e) => setPreviousEnd(e.target.value)}
                    required
                    className="text-xs"
                  />
                </div>
              </div>
            </div>

            <Button type="submit" size="sm" disabled={running}>
              {running ? "Investigating..." : "Run Investigation"}
            </Button>
          </form>
        </CardContent>
      )}
    </Card>
  );
}
