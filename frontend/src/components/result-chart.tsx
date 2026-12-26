"use client";

import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { Chart, Column } from "@/lib/api";
import { formatAxisDate, formatCell } from "@/lib/format";

// Validated categorical slots 1-3 (see --chart-1..3 in globals.css). The backend sends at most 3 series.
const SERIES = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)"];
const axis = { stroke: "var(--muted-foreground)", fontSize: 12, tickLine: false, axisLine: false };
const compact = new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 });

type Props = { chart: Chart; columns: Column[]; rows: unknown[][] };

export function ResultChart({ chart, columns, rows }: Props) {
  if (chart.type === "table") return null;
  const index = (name: string) => columns.findIndex((c) => c.name === name);

  if (chart.type === "stat") {
    const value = rows[0]?.[index(chart.y)];
    return (
      <div className="py-4">
        <div className="text-muted-foreground text-sm">{chart.y.replace(/_/g, " ")}</div>
        <div className="text-4xl font-semibold tabular-nums tracking-tight">{formatCell(value)}</div>
      </div>
    );
  }

  const data = rows.map((row) => Object.fromEntries(columns.map((c, i) => [c.name, row[i]])));
  const many = chart.y.length > 1; // a legend only when there is more than one series
  const xLabel = columns[index(chart.x)]?.kind === "date" ? formatAxisDate : formatCell;
  const tooltip = (
    <Tooltip
      formatter={(value) => formatCell(value)}
      labelFormatter={(label) => xLabel(label)}
      contentStyle={{
        background: "var(--popover)",
        border: "1px solid var(--border)",
        borderRadius: 8,
        color: "var(--popover-foreground)",
        fontSize: 12,
      }}
      cursor={chart.type === "bar" ? { fill: "var(--muted)" } : { stroke: "var(--border)" }}
    />
  );
  const common = (
    <>
      <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="0" />
      <XAxis dataKey={chart.x} {...axis} tickFormatter={(v) => xLabel(v)} minTickGap={8} interval={chart.type === "bar" && rows.length <= 8 ? 0 : "preserveEnd"} />
      <YAxis {...axis} width={56} tickFormatter={(v: number) => compact.format(v)} />
      {tooltip}
      {many && <Legend wrapperStyle={{ fontSize: 12, color: "var(--foreground)" }} />}
    </>
  );

  return (
    <figure aria-label={`${chart.type} chart of ${chart.y.join(", ")} by ${chart.x}`} className="h-72 w-full">
      <ResponsiveContainer width="100%" height="100%">
        {chart.type === "line" ? (
          <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            {common}
            {chart.y.map((y, i) => (
              <Line
                key={y}
                dataKey={y}
                stroke={SERIES[i]}
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4 }}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        ) : (
          <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap={4}>
            {common}
            {chart.y.map((y, i) => (
              <Bar
                key={y}
                dataKey={y}
                fill={SERIES[i]}
                radius={[4, 4, 0, 0]}
                maxBarSize={48}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        )}
      </ResponsiveContainer>
    </figure>
  );
}
