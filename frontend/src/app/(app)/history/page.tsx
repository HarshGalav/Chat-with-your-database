"use client";

import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type HistoryRow } from "@/lib/api";
import { formatMs } from "@/lib/format";

const STATUS: Record<HistoryRow["status"], { label: string; variant: "secondary" | "destructive" | "outline" }> = {
  ok: { label: "OK", variant: "secondary" },
  rejected: { label: "Rejected", variant: "destructive" },
  db_error: { label: "DB error", variant: "outline" },
  timeout: { label: "Timed out", variant: "outline" },
};

export default function HistoryPage() {
  const [rows, setRows] = useState<HistoryRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .history()
      .then(setRows)
      .catch(() => setError("Could not load your history."));
  }, []);

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl space-y-4 p-4">
        <div>
          <h1 className="text-xl font-semibold">History</h1>
          <p className="text-muted-foreground text-sm">
            Every query you ran or the model wrote, with its safety check result. Retries show as separate attempts.
          </p>
        </div>
        {error && (
          <p role="alert" className="text-destructive">
            {error}
          </p>
        )}
        {rows === null && !error && (
          <div className="space-y-2" aria-busy="true" aria-label="Loading history">
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-16 w-full" />
          </div>
        )}
        {rows?.length === 0 && <p className="text-muted-foreground">No queries yet. Ask something in Chat.</p>}
        <ul className="space-y-2">
          {rows?.map((r) => (
            <li key={r.id} className="rounded-lg border p-3">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <Badge variant={STATUS[r.status].variant}>{STATUS[r.status].label}</Badge>
                <span className="font-medium">{r.question ?? "Edited SQL"}</span>
                <span className="text-muted-foreground ml-auto text-xs">
                  {r.source === "llm" ? `attempt ${r.retries + 1}` : "edited"} · {formatMs(r.duration_ms)}
                  {r.row_count !== null && ` · ${r.row_count} rows`} ·{" "}
                  <time dateTime={r.created_at}>{new Date(r.created_at + "Z").toLocaleString()}</time>
                </span>
              </div>
              {(r.validation_reason || r.error) && (
                <p className="text-destructive mt-1 text-xs">{r.validation_reason ?? r.error}</p>
              )}
              <details className="mt-1">
                <summary className="text-muted-foreground hover:text-foreground cursor-pointer text-xs">SQL</summary>
                <pre className="bg-muted mt-1 overflow-x-auto rounded p-2 text-xs whitespace-pre-wrap">{r.sql}</pre>
              </details>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
