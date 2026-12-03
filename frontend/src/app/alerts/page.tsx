"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AlertTriangle, Bell, Info } from "lucide-react";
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
import { listAlerts, type AlertItem } from "@/lib/api";

export default function AnomalyMonitorPage() {
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<"all" | "new" | "read" | "dismissed">("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    listAlerts(statusFilter === "all" ? undefined : statusFilter)
      .then((items) => {
        if (active) {
          setAlerts(items);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load alerts.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [statusFilter]);

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />

      <main className="mx-auto w-full max-w-5xl flex-1 space-y-6 p-4 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-2">
              <Bell className="h-5 w-5" />
              <span>Anomaly Monitor</span>
            </h1>
            <p className="text-sm text-slate-600">
              In-app statistical alerts triggered by your metric monitors.
            </p>
          </div>

          <div className="flex items-center gap-2">
            {(["all", "new", "read", "dismissed"] as const).map((st) => (
              <Button
                key={st}
                size="sm"
                variant={statusFilter === st ? "default" : "outline"}
                onClick={() => setStatusFilter(st)}
                className="capitalize"
              >
                {st}
              </Button>
            ))}
          </div>
        </div>

        <Alert className="flex items-center gap-2.5 bg-slate-100 border-slate-300 text-slate-700">
          <Info className="h-4 w-4 shrink-0" />
          <span className="text-xs">
            Anomalies are statistical flags for review, not proven problems.
          </span>
        </Alert>

        {error && <Alert variant="destructive">{error}</Alert>}

        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Alerts ({alerts.length})
            </CardTitle>
            <CardDescription>
              Newest first. Click any alert to inspect the series and linked
              investigation.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <p className="py-8 text-center text-sm text-slate-500">
                Loading alerts...
              </p>
            ) : alerts.length === 0 ? (
              <p className="py-8 text-center text-sm text-slate-500">
                No alerts match the current filter.
              </p>
            ) : (
              <div className="divide-y divide-slate-200 rounded-md border border-slate-200">
                {alerts.map((a) => {
                  const isUnread = a.status === "new";
                  return (
                    <Link
                      key={a.id}
                      href={`/alerts/${a.id}`}
                      className={`block p-4 transition-colors hover:bg-slate-50 ${
                        isUnread ? "bg-amber-50/60" : "bg-white"
                      }`}
                    >
                      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            {isUnread && (
                              <Badge className="bg-red-600 text-white">
                                New
                              </Badge>
                            )}
                            <span className="font-semibold text-sm text-slate-900">
                              {a.dataset_name} — {a.metric_name}
                            </span>
                            <Badge variant="outline" className="capitalize">
                              {a.granularity}
                            </Badge>
                            <Badge variant="secondary" className="capitalize">
                              {a.status}
                            </Badge>
                          </div>
                          <p className="text-sm text-slate-700 flex items-center gap-1.5">
                            <AlertTriangle
                              className={`h-4 w-4 shrink-0 ${
                                a.direction === "down"
                                  ? "text-red-600"
                                  : "text-amber-600"
                              }`}
                            />
                            <span>{a.message}</span>
                          </p>
                        </div>

                        <span className="text-xs text-slate-500 shrink-0">
                          {new Date(a.created_at).toLocaleString()}
                        </span>
                      </div>
                    </Link>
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
