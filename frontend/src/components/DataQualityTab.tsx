"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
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
  getDatasetQuality,
  recomputeDatasetQuality,
  type QualityIssue,
  type QualityReportResponse,
} from "@/lib/api";

const ISSUE_TYPE_LABELS: Record<string, string> = {
  missing_values: "Missing Values",
  exact_duplicate_rows: "Exact Duplicate Rows",
  duplicate_id_values: "Duplicate ID Values",
  outlier_iqr: "Numeric Outliers (IQR)",
  outlier_zscore: "Numeric Outliers (Z-score)",
  numbers_stored_as_text: "Numbers Stored as Text",
  dates_stored_as_text: "Dates Stored as Text",
  inconsistent_categories: "Inconsistent Category Spellings",
};

function formatPercent(score: number): string {
  return `${(score * 100).toFixed(1)}%`;
}

export function DataQualityTab({ datasetId }: { datasetId: string }) {
  const [data, setData] = useState<QualityReportResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [recomputing, setRecomputing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadQuality = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await getDatasetQuality(datasetId);
      setData(resp);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to load data quality report."
      );
    } finally {
      setLoading(false);
    }
  }, [datasetId]);

  useEffect(() => {
    void loadQuality();
  }, [loadQuality]);

  async function handleRecompute() {
    setRecomputing(true);
    setError(null);
    try {
      const resp = await recomputeDatasetQuality(datasetId);
      setData(resp);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to recompute data quality report."
      );
    } finally {
      setRecomputing(false);
    }
  }

  if (loading) {
    return (
      <Card>
        <CardContent className="py-12 text-center text-sm text-slate-500">
          Loading data quality report...
        </CardContent>
      </Card>
    );
  }

  if (error) {
    return <Alert variant="destructive">{error}</Alert>;
  }

  if (!data) {
    return (
      <Card>
        <CardContent className="py-12 text-center text-sm text-slate-500">
          No data quality report available yet.
        </CardContent>
      </Card>
    );
  }

  const { report, version } = data;
  const metrics = report.metrics_json.metrics;
  const profile = report.metrics_json.profile;
  const issues = report.issues_json;

  // Group issues by issue_type
  const groupedIssues = issues.reduce<Record<string, QualityIssue[]>>(
    (acc, issue) => {
      if (!acc[issue.issue_type]) {
        acc[issue.issue_type] = [];
      }
      acc[issue.issue_type].push(issue);
      return acc;
    },
    {}
  );

  const metricOrder = ["completeness", "uniqueness", "validity", "consistency"];

  return (
    <div className="space-y-6">
      {/* Overall Score Header */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-4">
          <div>
            <CardTitle className="text-base">
              Overall Data Quality Score (v{version.version_no})
            </CardTitle>
            <CardDescription>
              Computed{" "}
              {new Date(report.created_at).toLocaleString()} •{" "}
              {profile.row_count.toLocaleString()} rows, {profile.column_count}{" "}
              columns, {profile.duplicate_row_count} duplicate row(s)
            </CardDescription>
          </div>
          <div className="flex items-center gap-4">
            <div className="text-right">
              <div className="text-3xl font-bold text-slate-900">
                {formatPercent(report.overall_score)}
              </div>
              <div className="text-xs text-slate-500">
                ({report.overall_score.toFixed(4)})
              </div>
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleRecompute()}
              disabled={recomputing}
            >
              <RefreshCw
                className={`h-4 w-4 ${recomputing ? "animate-spin" : ""}`}
              />
              <span>{recomputing ? "Recomputing..." : "Recompute"}</span>
            </Button>
          </div>
        </CardHeader>
      </Card>

      {/* Four Metrics */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {metricOrder.map((key) => {
          const m = metrics[key];
          if (!m) return null;
          return (
            <Card key={key}>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between">
                  <CardDescription className="capitalize font-medium text-slate-700">
                    {key}
                  </CardDescription>
                  <Badge variant="outline">
                    weight {(m.weight * 100).toFixed(0)}%
                  </Badge>
                </div>
                <CardTitle className="text-2xl">
                  {formatPercent(m.score)}
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-1 text-xs text-slate-500">
                <p className="font-mono text-[11px] text-slate-600">
                  {m.formula}
                </p>
                <p>{m.details}</p>
              </CardContent>
            </Card>
          );
        })}
      </div>

      {/* Per-column Profile Table */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Column Profile</CardTitle>
          <CardDescription>
            Inferred types, uniqueness, missing counts, and numeric summary
            statistics
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-auto rounded-md border border-slate-200">
            <Table>
              <TableHeader className="bg-slate-100">
                <TableRow>
                  <TableHead>Column</TableHead>
                  <TableHead>Inferred Type</TableHead>
                  <TableHead>Unique</TableHead>
                  <TableHead>Missing</TableHead>
                  <TableHead>Min</TableHead>
                  <TableHead>Max</TableHead>
                  <TableHead>Mean</TableHead>
                  <TableHead>Median</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {profile.columns.map((col) => (
                  <TableRow key={col.name}>
                    <TableCell className="font-medium">{col.name}</TableCell>
                    <TableCell>
                      <Badge variant="secondary">{col.inferred_type}</Badge>
                    </TableCell>
                    <TableCell>{col.unique_count.toLocaleString()}</TableCell>
                    <TableCell>{col.missing_count.toLocaleString()}</TableCell>
                    <TableCell>{col.min !== null ? col.min : "—"}</TableCell>
                    <TableCell>{col.max !== null ? col.max : "—"}</TableCell>
                    <TableCell>{col.mean !== null ? col.mean : "—"}</TableCell>
                    <TableCell>
                      {col.median !== null ? col.median : "—"}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>

      {/* Issues Grouped by Type */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Detected Issues ({issues.length})
          </CardTitle>
          <CardDescription>
            Issues grouped by type with affected counts and up to 5 example row
            indices (0-based)
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {issues.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">
              No quality issues detected in this dataset version.
            </p>
          ) : (
            Object.entries(groupedIssues).map(([issueType, group]) => (
              <div
                key={issueType}
                className="rounded-md border border-slate-200 p-4 space-y-3"
              >
                <div className="flex items-center justify-between">
                  <h4 className="font-semibold text-sm text-slate-900">
                    {ISSUE_TYPE_LABELS[issueType] || issueType}
                  </h4>
                  <Badge variant="secondary">{group.length} item(s)</Badge>
                </div>
                <div className="divide-y divide-slate-100">
                  {group.map((issue, idx) => (
                    <div
                      key={`${issueType}-${issue.column ?? "all"}-${idx}`}
                      className="py-2.5 flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="space-y-0.5">
                        <div className="flex items-center gap-2 text-sm">
                          {issue.column && (
                            <Badge variant="outline">{issue.column}</Badge>
                          )}
                          <span className="text-slate-700">
                            {issue.details}
                          </span>
                        </div>
                        <p className="text-xs text-slate-500">
                          Example rows:{" "}
                          {issue.example_rows.length > 0
                            ? issue.example_rows.join(", ")
                            : "—"}
                        </p>
                      </div>
                      <Badge className="self-start sm:self-center">
                        count: {issue.count}
                      </Badge>
                    </div>
                  ))}
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
