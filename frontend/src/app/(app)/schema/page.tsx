"use client";

import { EyeOff, Loader2, Pencil } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { ConnectionSelect, useConnections } from "@/components/connection-select";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, type SchemaTable } from "@/lib/api";
import { cn } from "@/lib/utils";

type Loaded = { tables: SchemaTable[] | null; error: string | null };

export default function SchemaPage() {
  // Results per database: switching shows the loading state, and a slow answer for the previous
  // database cannot overwrite the current one.
  const [loaded, setLoaded] = useState<Record<number, Loaded>>({});
  const [filter, setFilter] = useState("");
  const { connections, selected, select } = useConnections();
  const selectedId = selected?.id;
  const editable = selected?.kind === "postgres"; // the sample database is shared, so read-only

  const load = useCallback((id: number) => {
    api
      .schema(id)
      .then((tables) => setLoaded((all) => ({ ...all, [id]: { tables, error: null } })))
      .catch((e: unknown) => {
        const error = e instanceof Error ? e.message : "Could not load the schema.";
        setLoaded((all) => ({ ...all, [id]: { tables: null, error } }));
      });
  }, []);
  useEffect(() => {
    if (selectedId !== undefined) load(selectedId);
  }, [selectedId, load]);
  const current = selectedId === undefined ? undefined : loaded[selectedId];
  const tables = current?.tables ?? null;
  const error = current?.error ?? null;

  /** Save one table's descriptions and hidden switches. The hidden list is stored whole, so merge it here. */
  async function save(table: SchemaTable, descriptions: Record<string, string>, hiddenHere: Set<string>) {
    if (selectedId === undefined || !tables) return;
    const prefix = `${table.schema}.${table.name}`;
    const ownKeys = new Set([prefix, ...table.columns.map((c) => `${prefix}.${c.name}`)]);
    const hidden = tables
      .flatMap((t) => [
        ...(t.hidden ? [`${t.schema}.${t.name}`] : []),
        ...t.columns.filter((c) => c.hidden).map((c) => `${t.schema}.${t.name}.${c.name}`),
      ])
      .filter((k) => !ownKeys.has(k))
      .concat([...hiddenHere]);
    await api.updateConnection(selectedId, { descriptions, hidden });
    load(selectedId);
  }

  const term = filter.trim().toLowerCase();
  const shown = (tables ?? []).filter(
    (t) =>
      !term ||
      `${t.schema}.${t.name} ${t.comment} ${t.description}`.toLowerCase().includes(term) ||
      t.columns.some((c) => `${c.name} ${c.comment} ${c.description}`.toLowerCase().includes(term)),
  );

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl space-y-4 p-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold">Schema</h1>
            <p className="text-muted-foreground max-w-xl text-sm">
              {editable
                ? "The tables you can ask about. Describe what tables and columns mean, in your own words: the model reads your descriptions instead of the database's comments. Hide anything it should not use."
                : "The tables you can ask about. The comments are also what the model reads."}
            </p>
          </div>
          <ConnectionSelect connections={connections} value={selectedId ?? null} onChange={select} id="schema-connection" />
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
        {tables !== null && shown.length === 0 && (
          <p className="text-muted-foreground">{term ? `Nothing matches “${filter}”.` : "No tables."}</p>
        )}
        {shown.map((t) => (
          <TableCard key={`${selectedId}:${t.schema}.${t.name}`} table={t} editable={editable} onSave={save} />
        ))}
      </div>
    </div>
  );
}

function TableCard(props: {
  table: SchemaTable;
  editable: boolean;
  onSave: (table: SchemaTable, descriptions: Record<string, string>, hidden: Set<string>) => Promise<void>;
}) {
  const t = props.table;
  const prefix = `${t.schema}.${t.name}`;
  const [editing, setEditing] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function startEditing() {
    setDrafts(
      Object.fromEntries([[prefix, t.description], ...t.columns.map((c) => [`${prefix}.${c.name}`, c.description])]),
    );
    setHidden(
      new Set([
        ...(t.hidden ? [prefix] : []),
        ...t.columns.filter((c) => c.hidden).map((c) => `${prefix}.${c.name}`),
      ]),
    );
    setError(null);
    setEditing(true);
  }

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const original: Record<string, string> = Object.fromEntries([
        [prefix, t.description],
        ...t.columns.map((c) => [`${prefix}.${c.name}`, c.description]),
      ]);
      const changed = Object.fromEntries(Object.entries(drafts).filter(([k, v]) => v.trim() !== original[k]));
      await props.onSave(t, changed, hidden);
      setEditing(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save.");
    } finally {
      setSaving(false);
    }
  }

  const toggle = (key: string) => (e: React.ChangeEvent<HTMLInputElement>) => {
    const next = new Set(hidden);
    if (e.target.checked) next.add(key);
    else next.delete(key);
    setHidden(next);
  };
  const draft = (key: string) => ({
    value: drafts[key] ?? "",
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => setDrafts({ ...drafts, [key]: e.target.value }),
    maxLength: 500,
  });

  return (
    <Card id={prefix} className={cn("scroll-mt-4", t.hidden && !editing && "opacity-60")}>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          <h2 className="font-mono text-base">{prefix}</h2>
          <Badge variant="secondary">{t.schema}</Badge>
          {t.hidden && (
            <Badge variant="outline">
              <EyeOff className="size-3" aria-hidden /> Hidden from the model
            </Badge>
          )}
          {props.editable && !editing && (
            <Button variant="ghost" size="sm" className="ml-auto" onClick={startEditing} aria-label={`Edit ${prefix}`}>
              <Pencil className="size-3.5" /> Edit
            </Button>
          )}
        </CardTitle>
        {editing ? (
          <div className="space-y-2">
            <label className="block text-sm">
              <span className="sr-only">Description of {prefix}</span>
              <Input {...draft(prefix)} placeholder={t.comment || "What is in this table?"} />
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={hidden.has(prefix)} onChange={toggle(prefix)} />
              Hide this table: the model never sees it and queries on it are refused
            </label>
          </div>
        ) : (
          <CardDescription>{t.description || t.comment}</CardDescription>
        )}
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Column</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Description</TableHead>
              {editing && <TableHead>Hide</TableHead>}
            </TableRow>
          </TableHeader>
          <TableBody>
            {t.columns.map((c) => {
              const key = `${prefix}.${c.name}`;
              return (
                <TableRow key={c.name} className={cn(c.hidden && !editing && "text-muted-foreground")}>
                  <TableCell className="font-mono text-xs">
                    {c.name}
                    {c.hidden && !editing && <span className="sr-only"> (hidden from the model)</span>}
                    {c.hidden && !editing && <EyeOff className="ml-1 inline size-3" aria-hidden />}
                  </TableCell>
                  <TableCell className="text-muted-foreground font-mono text-xs">{c.type}</TableCell>
                  <TableCell className="text-sm whitespace-normal">
                    {editing ? (
                      <label>
                        <span className="sr-only">Description of {c.name}</span>
                        <Input {...draft(key)} placeholder={c.comment || "What does this column mean?"} className="h-8" />
                      </label>
                    ) : (
                      <>
                        {c.description || c.comment}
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
                      </>
                    )}
                  </TableCell>
                  {editing && (
                    <TableCell>
                      <input
                        type="checkbox"
                        checked={hidden.has(key)}
                        onChange={toggle(key)}
                        aria-label={`Hide ${c.name} from the model`}
                      />
                    </TableCell>
                  )}
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
        {editing && (
          <div className="mt-3 space-y-2">
            <p className="text-muted-foreground text-xs">
              A hidden column is left out of the prompt, but the validator works per table: to make a column
              unreadable, don’t grant it to the read-only user.
            </p>
            {error && (
              <p role="alert" className="text-destructive text-sm">
                {error}
              </p>
            )}
            <div className="flex gap-2">
              <Button size="sm" onClick={save} disabled={saving}>
                {saving && <Loader2 className="size-4 animate-spin" />} Save
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)} disabled={saving}>
                Cancel
              </Button>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
