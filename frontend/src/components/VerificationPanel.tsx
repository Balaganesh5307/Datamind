"use client";

import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  HelpCircle,
} from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import type { AnalysisRun } from "@/lib/api";

const CHECK_LABELS: Record<string, string> = {
  number_check: "Number Check (Answer vs SQL Result)",
  percentage_change_check: "Percentage Change Recalculation",
  independent_recomputation: "Independent Recomputation (Pandas)",
};

export function VerificationBadge({
  status,
}: {
  status: AnalysisRun["verification_status"];
}) {
  if (status === "verified") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-800">
        <CheckCircle2 className="h-3.5 w-3.5" />
        Verified
      </span>
    );
  }
  if (status === "partially_verified") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">
        <HelpCircle className="h-3.5 w-3.5" />
        Partially Verified
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md bg-red-100 px-2 py-0.5 text-xs font-medium text-red-800">
        <AlertTriangle className="h-3.5 w-3.5" />
        Verification Failed
      </span>
    );
  }
  return null;
}

export function VerificationPanel({ run }: { run: AnalysisRun }) {
  const [open, setOpen] = useState(run.verification_status === "failed");
  const ver = run.verification_json;
  const ev = run.evidence_json;

  if (!run.verification_status && !ver && !ev) {
    return null;
  }

  const checks = ver?.checks ?? {};
  const failedChecks = Object.entries(checks)
    .filter(([, detail]) => detail?.status === "fail")
    .map(([key, detail]) => ({
      label: CHECK_LABELS[key] || key,
      details: detail?.details || "Check failed",
    }));

  return (
    <div className="space-y-3">
      {run.verification_status === "failed" && (
        <Alert variant="destructive" className="space-y-1">
          <div className="flex items-center gap-2 font-semibold">
            <AlertTriangle className="h-4 w-4" />
            <span>Verification Failed — Do not rely on this answer without checking</span>
          </div>
          {failedChecks.length > 0 ? (
            <ul className="list-disc pl-5 text-xs space-y-0.5">
              {failedChecks.map((fc) => (
                <li key={fc.label}>
                  <strong>{fc.label}:</strong> {fc.details}
                </li>
              ))}
            </ul>
          ) : (
            ver?.error && <p className="text-xs">{ver.error}</p>
          )}
        </Alert>
      )}

      <div className="rounded-md border border-slate-200 bg-slate-50">
        <button
          type="button"
          onClick={() => setOpen((prev) => !prev)}
          className="flex w-full items-center justify-between px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-100 cursor-pointer"
        >
          <span className="flex items-center gap-2">
            {open ? (
              <ChevronDown className="h-3.5 w-3.5" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5" />
            )}
            <span>Verification, Evidence &amp; Uncertainty</span>
            <VerificationBadge status={run.verification_status} />
          </span>
          <span className="text-[11px] text-slate-500">
            {open ? "Hide" : "Show"}
          </span>
        </button>

        {open && (
          <div className="border-t border-slate-200 bg-white p-4 space-y-4 text-xs">
            {/* Checks */}
            {Object.keys(checks).length > 0 && (
              <div className="space-y-2">
                <h5 className="font-semibold text-slate-900">
                  Verification Checks
                </h5>
                <div className="divide-y divide-slate-100 rounded-md border border-slate-200">
                  {Object.entries(checks).map(([key, detail]) => (
                    <div key={key} className="p-2.5 space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-slate-800">
                          {CHECK_LABELS[key] || key}
                        </span>
                        <Badge
                          variant={
                            detail?.status === "pass"
                              ? "default"
                              : detail?.status === "fail"
                              ? "outline"
                              : "secondary"
                          }
                          className={
                            detail?.status === "fail"
                              ? "border-red-400 text-red-700 bg-red-50"
                              : detail?.status === "pass"
                              ? "bg-emerald-700 text-white"
                              : ""
                          }
                        >
                          {detail?.status || "unknown"}
                        </Badge>
                      </div>
                      {detail?.details && (
                        <p className="text-slate-600">{detail.details}</p>
                      )}
                      {key === "number_check" &&
                        Array.isArray(detail?.items) &&
                        detail.items.length > 0 && (
                          <div className="text-[11px] text-slate-500">
                            Inputs:{" "}
                            {detail.items
                              .map(
                                (it: { raw: string; passed: boolean; matched_value: number | null }) =>
                                  `${it.raw} (${it.passed ? `matched ${it.matched_value}` : "unmatched"})`
                              )
                              .join("; ")}
                          </div>
                        )}
                      {key === "independent_recomputation" && detail?.spec && (
                        <pre className="mt-1 overflow-x-auto rounded bg-slate-100 p-2 text-[11px] text-slate-700">
                          {JSON.stringify(detail.spec, null, 2)}
                        </pre>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Evidence */}
            {ev && (
              <div className="space-y-2">
                <h5 className="font-semibold text-slate-900">
                  Deterministic Evidence
                </h5>
                <div className="grid gap-2 sm:grid-cols-2 rounded-md border border-slate-200 p-3 bg-slate-50">
                  <div>
                    <span className="text-slate-500">Dataset &amp; Version:</span>{" "}
                    <span className="font-medium text-slate-900">
                      {ev.dataset_name} (v{ev.dataset_version})
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500">Execution ID:</span>{" "}
                    <span className="font-mono text-[11px] text-slate-800">
                      {ev.execution_id}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500">Columns Used:</span>{" "}
                    <span className="font-medium text-slate-900">
                      {ev.columns_used?.length ? ev.columns_used.join(", ") : "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500">Operations:</span>{" "}
                    <span className="font-medium text-slate-900">
                      {ev.aggregate_operations?.length
                        ? ev.aggregate_operations.join(", ")
                        : "Select"}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500">Group By:</span>{" "}
                    <span className="font-medium text-slate-900">
                      {ev.group_by?.length ? ev.group_by.join(", ") : "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500">Filters:</span>{" "}
                    <span className="font-medium text-slate-900">
                      {ev.filters?.length ? ev.filters.join(" AND ") : "—"}
                    </span>
                  </div>
                  <div className="sm:col-span-2">
                    <span className="text-slate-500">Formula:</span>{" "}
                    <span className="font-medium text-slate-900">
                      {ev.formula_description}
                    </span>
                  </div>
                </div>
              </div>
            )}

            {/* Uncertainty Notes */}
            {Array.isArray(ver?.uncertainty_notes) &&
              ver.uncertainty_notes.length > 0 && (
                <div className="space-y-1.5">
                  <h5 className="font-semibold text-slate-900">
                    Assumptions &amp; Caveats
                  </h5>
                  <ul className="list-disc pl-5 space-y-1 text-slate-600">
                    {ver.uncertainty_notes.map((note, idx) => (
                      <li key={idx}>{note}</li>
                    ))}
                  </ul>
                </div>
              )}
          </div>
        )}
      </div>
    </div>
  );
}
