"use client";

import { AlertTriangle, Download, HelpCircle, Pencil, Play, SearchX, ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";

import { ResultChart } from "@/components/result-chart";
import { ResultsTable } from "@/components/results-table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { api, type Answer, type RunResult } from "@/lib/api";
import { downloadCsv, formatMs } from "@/lib/format";

type Props = { messageId: number | null; answer: Answer; rating: number | null };

export function AnswerCard({ messageId, answer, rating: initialRating }: Props) {
  // An edited and rerun query replaces what is shown; the original answer stays in the conversation.
  const [edited, setEdited] = useState<RunResult | null>(null);
  const result = edited ?? answer;
  const sql = edited?.sql ?? answer.sql;
  const [view, setView] = useState<"chart" | "table">(result.chart.type === "table" ? "table" : "chart");
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(sql ?? "");
  const [running, setRunning] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const [rating, setRating] = useState(initialRating);

  async function rerun() {
    setRunning(true);
    setEditError(null);
    try {
      const run = await api.runSql(draft, messageId ?? undefined);
      setEdited(run);
      setView(run.chart.type === "table" ? "table" : "chart");
      setEditing(false);
    } catch (e) {
      setEditError(e instanceof Error ? e.message : "The query failed");
    } finally {
      setRunning(false);
    }
  }

  async function rate(value: 1 | -1) {
    if (messageId === null) return;
    setRating(value);
    try {
      await api.feedback(messageId, value);
    } catch {
      setRating(initialRating);
    }
  }

  const hasRows = (answer.status === "answered" || edited) && result.columns.length > 0;
  const chartable = result.chart.type !== "table";

  return (
    <Card className="gap-4 py-4">
      <CardContent className="space-y-4 px-4">
        {answer.status === "clarify" && (
          <Notice icon={<HelpCircle className="size-4" />} title="I need a bit more detail">
            {answer.clarifying_question}
          </Notice>
        )}
        {answer.status === "unanswerable" && (
          <Notice icon={<SearchX className="size-4" />} title="This data can't answer that">
            I looked at {answer.tables.join(", ")} and did not find what the question needs, so I won&apos;t guess.
          </Notice>
        )}
        {answer.status === "failed" && !edited && (
          <Notice icon={<AlertTriangle className="text-destructive size-4" />} title="I couldn't answer that">
            {answer.error}
          </Notice>
        )}

        {answer.summary && !edited && <p className="leading-relaxed">{answer.summary}</p>}
        {edited && <Badge variant="secondary">Edited query: {edited.row_count} rows</Badge>}

        {hasRows && (
          <>
            {chartable && (
              <div role="group" aria-label="Show results as" className="bg-muted inline-flex rounded-md p-0.5">
                {(["chart", "table"] as const).map((v) => (
                  <Button
                    key={v}
                    size="sm"
                    variant={view === v ? "secondary" : "ghost"}
                    className={view === v ? "bg-background shadow-sm" : undefined}
                    aria-pressed={view === v}
                    onClick={() => setView(v)}
                  >
                    {v === "chart" ? "Chart" : "Table"}
                  </Button>
                ))}
              </div>
            )}
            {view === "chart" && chartable ? (
              <ResultChart chart={result.chart} columns={result.columns} rows={result.rows} />
            ) : (
              <ResultsTable columns={result.columns} rows={result.rows} />
            )}
            <p className="text-muted-foreground text-xs">
              {result.row_count} {result.row_count === 1 ? "row" : "rows"}
              {result.truncated && " (cut off at the row limit)"}
              {!edited && answer.retries > 0 && ` · ${answer.retries} ${answer.retries === 1 ? "retry" : "retries"}`}
              {!edited && answer.timings_ms.total !== undefined && ` · ${formatMs(answer.timings_ms.total)}`}
              {edited && ` · ${formatMs(edited.duration_ms)}`}
            </p>
          </>
        )}

        {answer.assumptions.length > 0 && !edited && (
          <div className="text-sm">
            <div className="text-muted-foreground mb-1 font-medium">Assumptions</div>
            <ul className="list-disc space-y-0.5 pl-5">
              {answer.assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          </div>
        )}

        {sql && (
          <details className="group rounded-md border" open={editing || undefined}>
            <summary className="text-muted-foreground hover:text-foreground cursor-pointer px-3 py-2 text-sm font-medium">
              SQL
            </summary>
            <div className="space-y-2 border-t p-3">
              {editing ? (
                <>
                  <label htmlFor={`sql-${messageId}`} className="sr-only">
                    Edit SQL
                  </label>
                  <Textarea
                    id={`sql-${messageId}`}
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    className="min-h-32 font-mono text-xs"
                    spellCheck={false}
                  />
                  {editError && (
                    <p role="alert" className="text-destructive text-sm">
                      {editError}
                    </p>
                  )}
                  <div className="flex gap-2">
                    <Button size="sm" onClick={rerun} disabled={running || !draft.trim()}>
                      <Play className="size-3.5" /> {running ? "Running…" : "Run"}
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                      Cancel
                    </Button>
                  </div>
                  <p className="text-muted-foreground text-xs">
                    Edited SQL goes through the same safety checks: one read-only SELECT on the demo tables.
                  </p>
                </>
              ) : (
                <>
                  <pre className="bg-muted overflow-x-auto rounded p-2 text-xs whitespace-pre-wrap">{sql}</pre>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      setDraft(sql);
                      setEditing(true);
                    }}
                  >
                    <Pencil className="size-3.5" /> Edit SQL
                  </Button>
                </>
              )}
            </div>
          </details>
        )}

        <div className="flex flex-wrap items-center gap-2">
          {hasRows && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => downloadCsv("query-result.csv", result.columns, result.rows)}
            >
              <Download className="size-3.5" /> CSV
            </Button>
          )}
          {messageId !== null && (
            <div className="ml-auto flex gap-1" role="group" aria-label="Rate this answer">
              <Button
                size="icon"
                variant={rating === 1 ? "secondary" : "ghost"}
                aria-label="Good answer"
                aria-pressed={rating === 1}
                onClick={() => rate(1)}
              >
                <ThumbsUp className="size-4" />
              </Button>
              <Button
                size="icon"
                variant={rating === -1 ? "secondary" : "ghost"}
                aria-label="Bad answer"
                aria-pressed={rating === -1}
                onClick={() => rate(-1)}
              >
                <ThumbsDown className="size-4" />
              </Button>
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function Notice({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-3">
      <div className="mt-0.5">{icon}</div>
      <div>
        <div className="font-medium">{title}</div>
        <div className="text-muted-foreground text-sm">{children}</div>
      </div>
    </div>
  );
}
