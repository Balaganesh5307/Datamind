"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Pencil, Plus, Trash2, X } from "lucide-react";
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
  createMetric,
  deleteMetric,
  listMetrics,
  updateMetric,
  type MetricDefinition,
  type MetricDefinitionJson,
  type MetricFilterItem,
  type SchemaColumn,
} from "@/lib/api";

interface FilterDraft {
  column: string;
  op: MetricFilterItem["op"];
  valueText: string;
}

const AGGREGATIONS: MetricDefinitionJson["aggregation"][] = [
  "sum",
  "count",
  "count_distinct",
  "avg",
  "min",
  "max",
];

const OPS: { value: MetricFilterItem["op"]; label: string }[] = [
  { value: "eq", label: "=" },
  { value: "neq", label: "!=" },
  { value: "in", label: "in (comma-separated)" },
  { value: "gt", label: ">" },
  { value: "lt", label: "<" },
  { value: "between", label: "between (low, high)" },
];

function parseFilterValue(op: MetricFilterItem["op"], text: string): string | number | (string | number)[] {
  const trimmed = text.trim();
  if (op === "in" || op === "between") {
    return trimmed
      .split(",")
      .map((part) => {
        const p = part.trim();
        const n = Number(p);
        return p !== "" && !Number.isNaN(n) ? n : p;
      })
      .filter((x) => x !== "");
  }
  const n = Number(trimmed);
  if (trimmed !== "" && !Number.isNaN(n) && (op === "gt" || op === "lt")) {
    return n;
  }
  return trimmed;
}

function formatFilterValue(val: MetricFilterItem["value"]): string {
  if (Array.isArray(val)) {
    return val.join(", ");
  }
  return String(val ?? "");
}

export function BusinessContextTab({
  datasetId,
  schema,
}: {
  datasetId: string;
  schema: SchemaColumn[];
}) {
  const [metrics, setMetrics] = useState<MetricDefinition[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Form state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [aggregation, setAggregation] =
    useState<MetricDefinitionJson["aggregation"]>("sum");
  const [column, setColumn] = useState<string>(schema[0]?.name ?? "");
  const [dateColumn, setDateColumn] = useState<string>("");
  const [filters, setFilters] = useState<FilterDraft[]>([]);

  const loadMetrics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await listMetrics(datasetId);
      setMetrics(items);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load metric definitions."
      );
    } finally {
      setLoading(false);
    }
  }, [datasetId]);

  useEffect(() => {
    let active = true;
    listMetrics(datasetId)
      .then((items) => {
        if (active) setMetrics(items);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load metric definitions.");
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
    setName("");
    setDescription("");
    setAggregation("sum");
    setColumn(schema[0]?.name ?? "");
    setDateColumn("");
    setFilters([]);
  }

  function startEdit(m: MetricDefinition) {
    setEditingId(m.id);
    setName(m.name);
    setDescription(m.description);
    setAggregation(m.definition_json.aggregation);
    setColumn(m.definition_json.column ?? "");
    setDateColumn(m.definition_json.date_column ?? "");
    setFilters(
      (m.definition_json.filters || []).map((f) => ({
        column: f.column,
        op: f.op,
        valueText: formatFilterValue(f.value),
      }))
    );
    setError(null);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);

    if (!name.trim()) {
      setError("Metric name is required.");
      return;
    }

    const defJson: MetricDefinitionJson = {
      aggregation,
      column: aggregation === "count" && !column ? null : column || null,
      filters: filters
        .filter((f) => f.column && f.valueText.trim() !== "")
        .map((f) => ({
          column: f.column,
          op: f.op,
          value: parseFilterValue(f.op, f.valueText),
        })),
      date_column: dateColumn || null,
    };

    setSaving(true);
    try {
      if (editingId) {
        await updateMetric(datasetId, editingId, {
          name: name.trim(),
          description: description.trim(),
          definition_json: defJson,
        });
      } else {
        await createMetric(datasetId, {
          name: name.trim(),
          description: description.trim(),
          definition_json: defJson,
        });
      }
      resetForm();
      await loadMetrics();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to save metric definition."
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(m: MetricDefinition) {
    if (!window.confirm(`Delete metric "${m.name}"?`)) return;
    setError(null);
    try {
      await deleteMetric(datasetId, m.id);
      if (editingId === m.id) resetForm();
      await loadMetrics();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to delete metric definition."
      );
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      {/* Create / Edit Form */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            {editingId ? "Edit Metric Definition" : "Define a Business Metric"}
          </CardTitle>
          <CardDescription>
            Structured metrics are used consistently by both the AI Analyst and
            independent verification.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            {error && <Alert variant="destructive">{error}</Alert>}

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-700">
                Metric Name
              </label>
              <Input
                placeholder="e.g. Revenue"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-700">
                Description (optional)
              </label>
              <Input
                placeholder="e.g. Total sales excluding cancelled orders"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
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
                  className="flex h-9 w-full rounded-md border border-slate-300 bg-white px-3 text-sm"
                >
                  {AGGREGATIONS.map((agg) => (
                    <option key={agg} value={agg}>
                      {agg}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-700">
                  Column {aggregation === "count" ? "(optional)" : ""}
                </label>
                <select
                  value={column}
                  onChange={(e) => setColumn(e.target.value)}
                  className="flex h-9 w-full rounded-md border border-slate-300 bg-white px-3 text-sm"
                >
                  {aggregation === "count" && <option value="">* (all rows)</option>}
                  {schema.map((col) => (
                    <option key={col.name} value={col.name}>
                      {col.name} ({col.dtype})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-700">
                Default Date Column (optional)
              </label>
              <select
                value={dateColumn}
                onChange={(e) => setDateColumn(e.target.value)}
                className="flex h-9 w-full rounded-md border border-slate-300 bg-white px-3 text-sm"
              >
                <option value="">None</option>
                {schema.map((col) => (
                  <option key={col.name} value={col.name}>
                    {col.name}
                  </option>
                ))}
              </select>
            </div>

            {/* Filters */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label className="text-xs font-medium text-slate-700">
                  Filters (optional)
                </label>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setFilters((prev) => [
                      ...prev,
                      {
                        column: schema[0]?.name ?? "",
                        op: "neq",
                        valueText: "",
                      },
                    ])
                  }
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span>Add filter</span>
                </Button>
              </div>

              {filters.map((flt, idx) => (
                <div key={idx} className="flex items-center gap-2">
                  <select
                    value={flt.column}
                    onChange={(e) =>
                      setFilters((prev) =>
                        prev.map((item, i) =>
                          i === idx ? { ...item, column: e.target.value } : item
                        )
                      )
                    }
                    className="h-9 rounded-md border border-slate-300 bg-white px-2 text-xs flex-1"
                  >
                    {schema.map((col) => (
                      <option key={col.name} value={col.name}>
                        {col.name}
                      </option>
                    ))}
                  </select>
                  <select
                    value={flt.op}
                    onChange={(e) =>
                      setFilters((prev) =>
                        prev.map((item, i) =>
                          i === idx
                            ? {
                                ...item,
                                op: e.target.value as MetricFilterItem["op"],
                              }
                            : item
                        )
                      )
                    }
                    className="h-9 rounded-md border border-slate-300 bg-white px-2 text-xs"
                  >
                    {OPS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                  <Input
                    placeholder="value"
                    value={flt.valueText}
                    onChange={(e) =>
                      setFilters((prev) =>
                        prev.map((item, i) =>
                          i === idx
                            ? { ...item, valueText: e.target.value }
                            : item
                        )
                      )
                    }
                    className="flex-1 text-xs"
                  />
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    onClick={() =>
                      setFilters((prev) => prev.filter((_, i) => i !== idx))
                    }
                  >
                    <X className="h-4 w-4" />
                  </Button>
                </div>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <Button type="submit" disabled={saving}>
                {saving
                  ? "Saving..."
                  : editingId
                  ? "Update Metric"
                  : "Create Metric"}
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

      {/* Saved Metrics List */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Saved Metrics ({metrics.length})
          </CardTitle>
          <CardDescription>
            Metrics defined for this dataset
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p className="py-8 text-center text-sm text-slate-500">
              Loading metrics...
            </p>
          ) : metrics.length === 0 ? (
            <p className="py-8 text-center text-sm text-slate-500">
              No metric definitions yet. Create one on the left.
            </p>
          ) : (
            <div className="divide-y divide-slate-200 rounded-md border border-slate-200">
              {metrics.map((m) => (
                <div
                  key={m.id}
                  className="p-3.5 flex items-start justify-between gap-3"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-sm text-slate-900">
                        {m.name}
                      </span>
                      <Badge variant="secondary">
                        {m.definition_json.aggregation}(
                        {m.definition_json.column || "*"})
                      </Badge>
                    </div>
                    {m.description && (
                      <p className="text-xs text-slate-600">{m.description}</p>
                    )}
                    {m.definition_json.filters?.length > 0 && (
                      <p className="text-xs font-mono text-slate-500">
                        WHERE{" "}
                        {m.definition_json.filters
                          .map(
                            (f) =>
                              `${f.column} ${f.op} ${JSON.stringify(f.value)}`
                          )
                          .join(" AND ")}
                      </p>
                    )}
                    {m.definition_json.date_column && (
                      <p className="text-[11px] text-slate-500">
                        Date axis: {m.definition_json.date_column}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-1 shrink-0">
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => startEdit(m)}
                      title="Edit metric"
                    >
                      <Pencil className="h-4 w-4" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => void handleDelete(m)}
                      title="Delete metric"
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
  );
}
