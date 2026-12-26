"use client";

import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, type SchemaTable } from "@/lib/api";

export default function SchemaPage() {
  const [tables, setTables] = useState<SchemaTable[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");

  useEffect(() => {
    api
      .schema()
      .then(setTables)
      .catch(() => setError("Could not load the schema."));
  }, []);

  const term = filter.trim().toLowerCase();
  const shown = (tables ?? []).filter(
    (t) =>
      !term ||
      `${t.schema}.${t.name} ${t.comment}`.toLowerCase().includes(term) ||
      t.columns.some((c) => `${c.name} ${c.comment}`.toLowerCase().includes(term)),
  );

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl space-y-4 p-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold">Schema</h1>
            <p className="text-muted-foreground text-sm">
              The tables you can ask about. The comments are also what the model reads.
            </p>
          </div>
          <div className="w-full sm:w-64">
            <label htmlFor="schema-filter" className="sr-only">
              Filter tables and columns
            </label>
            <Input
              id="schema-filter"
              placeholder="Filter tables and columns…"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
          </div>
        </div>
        {error && (
          <p role="alert" className="text-destructive">
            {error}
          </p>
        )}
        {tables === null && !error && (
          <div className="space-y-3" aria-busy="true" aria-label="Loading schema">
            <Skeleton className="h-40 w-full" />
            <Skeleton className="h-40 w-full" />
          </div>
        )}
        {tables !== null && shown.length === 0 && <p className="text-muted-foreground">Nothing matches “{filter}”.</p>}
        {shown.map((t) => (
          <Card key={`${t.schema}.${t.name}`} id={`${t.schema}.${t.name}`} className="scroll-mt-4">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <h2 className="font-mono text-base">
                  {t.schema}.{t.name}
                </h2>
                <Badge variant="secondary">{t.schema}</Badge>
              </CardTitle>
              <CardDescription>{t.comment}</CardDescription>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Column</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Description</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {t.columns.map((c) => (
                    <TableRow key={c.name}>
                      <TableCell className="font-mono text-xs">{c.name}</TableCell>
                      <TableCell className="text-muted-foreground font-mono text-xs">{c.type}</TableCell>
                      <TableCell className="text-sm whitespace-normal">
                        {c.comment}
                        {c.references && (
                          <>
                            {" "}
                            <a
                              className="text-[var(--chart-1)] underline-offset-2 hover:underline"
                              href={`#${c.references.split(".").slice(0, 2).join(".")}`}
                            >
                              → {c.references}
                            </a>
                          </>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
