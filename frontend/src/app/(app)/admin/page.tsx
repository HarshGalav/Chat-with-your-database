"use client";

import { useEffect, useState } from "react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, type AdminStats } from "@/lib/api";

/** Usage and outcomes for the operator (ADMIN_EMAILS). Counts only; no data from users' own databases. */
export default function AdminPage() {
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .adminStats()
      .then(setStats)
      .catch(() => setError("Not available."));
  }, []);

  if (error) return <p className="text-destructive p-6">{error}</p>;
  if (!stats) return <Skeleton className="m-6 h-64 max-w-3xl" aria-label="Loading" />;

  const ran = stats.outcomes_7d.filter((o) => o.status === "ok").reduce((n, o) => n + o.count, 0);
  const all = stats.outcomes_7d.reduce((n, o) => n + o.count, 0);
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl space-y-4 p-4">
        <h1 className="text-xl font-semibold">Admin</h1>
        <div className="grid gap-3 sm:grid-cols-4">
          <Tile label="Users" value={stats.totals.users} />
          <Tile label="Guests now" value={stats.totals.guests_now} />
          <Tile label="Connected databases" value={stats.totals.connected_databases} />
          <Tile
            label="Thumbs up / down (30 days)"
            value={`${stats.ratings_30d.up} / ${stats.ratings_30d.down}`}
          />
        </div>
        <Card>
          <CardHeader>
            <CardTitle>Last 14 days</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Day</TableHead>
                  <TableHead className="text-right">Questions</TableHead>
                  <TableHead className="text-right">Sign-ups</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {stats.days.map((d) => (
                  <TableRow key={d.day}>
                    <TableCell>{d.day}</TableCell>
                    <TableCell className="text-right tabular-nums">{d.questions}</TableCell>
                    <TableCell className="text-right tabular-nums">{d.signups}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>
              Queries, last 7 days: {ran} of {all} ran
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="text-sm">
              {stats.outcomes_7d.map((o) => (
                <li key={`${o.source}-${o.status}`}>
                  {o.source === "llm" ? "Model-written" : "User-edited"}, {o.status}: {o.count}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Slowest queries on the sample database (7 days)</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {stats.slowest_sample_queries_7d.length === 0 && <p className="text-sm">None yet.</p>}
            {stats.slowest_sample_queries_7d.map((q) => (
              <div key={`${q.at}-${q.duration_ms}`} className="rounded-md border p-2">
                <p className="text-muted-foreground text-xs">
                  {q.duration_ms} ms · {q.status} · {q.at.slice(0, 16).replace("T", " ")}
                </p>
                <pre className="mt-1 overflow-x-auto font-mono text-xs whitespace-pre-wrap">{q.sql}</pre>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function Tile({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="rounded-lg border p-3">
      <p className="text-muted-foreground text-xs">{label}</p>
      <p className="text-2xl font-semibold tabular-nums">{value}</p>
    </div>
  );
}
