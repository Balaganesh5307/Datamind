"use client";

import dynamic from "next/dynamic";
import type { ChartSuggestion } from "@/lib/api";

const ReactECharts = dynamic(() => import("echarts-for-react"), { ssr: false });

export function AnalystChart({
  chart,
  rows,
}: {
  chart: ChartSuggestion;
  rows: Record<string, string | number | boolean | null>[];
}) {
  if (chart.type === "none" || !chart.x_key || !chart.y_key || rows.length === 0) {
    return null;
  }

  const xKey = chart.x_key;
  const yKey = chart.y_key;
  const xData = rows.map((r) => String(r[xKey] ?? ""));
  const yData = rows.map((r) => {
    const val = r[yKey];
    return typeof val === "number" ? val : Number(val ?? 0);
  });

  const option = {
    tooltip: {
      trigger: "axis",
    },
    grid: {
      left: 56,
      right: 24,
      top: 24,
      bottom: 48,
    },
    xAxis: {
      type: "category",
      data: xData,
      axisLabel: {
        rotate: xData.length > 8 ? 25 : 0,
      },
    },
    yAxis: {
      type: "value",
      name: yKey,
    },
    series: [
      {
        name: yKey,
        type: chart.type,
        data: yData,
        smooth: chart.type === "line",
        itemStyle: {
          color: "#0f172a",
        },
      },
    ],
  };

  return (
    <div className="rounded-md border border-slate-200 bg-white p-3">
      <ReactECharts option={option} style={{ height: 280, width: "100%" }} />
    </div>
  );
}
