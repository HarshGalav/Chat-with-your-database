"use client";

import { Check, Copy, Loader2, RefreshCw, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { useUser } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { api, type ConnectionForm, type ConnectionList, type DbConnection } from "@/lib/api";

const EMPTY: ConnectionForm = { host: "", port: 5432, database: "", user: "", password: "", sslmode: "require" };

export default function ConnectionsPage() {
  const user = useUser();
  const [data, setData] = useState<ConnectionList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(() => {
    api
      .connections()
      .then(setData)
      .catch(() => setError("Could not load your databases."));
  }, []);
  useEffect(load, [load]);

  async function refresh(id: number) {
    setBusyId(id);
    setNotice(null);
    try {
      const result = await api.refreshConnection(id);
      setNotice(`${result.name}: schema re-read, ${result.tables} tables.`);
      load();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not refresh.");
    } finally {
      setBusyId(null);
    }
  }

  async function remove(id: number, name: string) {
    if (!window.confirm(`Disconnect ${name}? Its stored password, conversations and query history are deleted.`)) return;
    setBusyId(id);
    try {
      await api.deleteConnection(id);
      load();
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-3xl space-y-6 p-4">
        <div>
          <h1 className="text-xl font-semibold">Databases</h1>
          <p className="text-muted-foreground text-sm">
            Connect your own Postgres with a read-only user. Every query is checked, runs in a read-only transaction
            and stops after 5 seconds.
          </p>
        </div>

        {error && (
          <p role="alert" className="text-destructive">
            {error}
          </p>
        )}
        {data === null && !error && <Skeleton className="h-32 w-full" aria-label="Loading databases" />}

        {data && (
          <ul className="space-y-2" aria-label="Your databases">
            {data.connections.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-2 rounded-lg border p-3">
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-2 font-medium">
                    {c.name}
                    {c.kind === "sample" && <Badge variant="secondary">Sample</Badge>}
                  </p>
                  <p className="text-muted-foreground truncate font-mono text-xs">
                    {c.kind === "sample"
                      ? "Synthetic lending and store data, read-only"
                      : `${c.user}@${c.host}:${c.port}/${c.database} · ${c.schemas.join(", ")}`}
                  </p>
                </div>
                {c.kind !== "sample" && (
                  <div className="flex gap-1">
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={busyId === c.id}
                      onClick={() => refresh(c.id)}
                      aria-label={`Re-read the schema of ${c.name}`}
                    >
                      <RefreshCw className={busyId === c.id ? "size-4 animate-spin" : "size-4"} /> Refresh
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={busyId === c.id}
                      onClick={() => remove(c.id, c.name)}
                      aria-label={`Disconnect ${c.name}`}
                    >
                      <Trash2 className="size-4" /> Disconnect
                    </Button>
                  </div>
                )}
                {c.kind !== "sample" && <ConnectionSettings connection={c} onSaved={load} />}
              </li>
            ))}
          </ul>
        )}
        {notice && (
          <p role="status" className="text-sm">
            {notice}
          </p>
        )}

        {data &&
          (data.can_connect ? (
            <ConnectForm sslmodes={data.sslmodes} readOnlySql={data.read_only_sql} onSaved={load} />
          ) : (
            <Card>
              <CardHeader>
                <CardTitle>Connect your own database</CardTitle>
                <CardDescription>
                  {user?.is_guest
                    ? "The demo account can only use the sample database. Sign out and create a free account to connect your own."
                    : "Connecting databases is turned off on this server (no encryption key is set)."}
                </CardDescription>
              </CardHeader>
            </Card>
          ))}
      </div>
    </div>
  );
}

function ConnectForm({ sslmodes, readOnlySql, onSaved }: { sslmodes: string[]; readOnlySql: string; onSaved: () => void }) {
  const [form, setForm] = useState<ConnectionForm>(EMPTY);
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");
  const [schemas, setSchemas] = useState<string[] | null>(null); // visible schemas, after a successful test
  const [chosen, setChosen] = useState<string[]>([]);
  const [busy, setBusy] = useState<"test" | "save" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const set = (field: keyof ConnectionForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setForm({ ...form, [field]: field === "port" ? Number(e.target.value) : e.target.value });
    setSchemas(null); // details changed: test again
  };

  async function test() {
    setBusy("test");
    setError(null);
    try {
      const result = await api.testConnection(form);
      setSchemas(result.schemas);
      setChosen(result.schemas.includes("public") ? ["public"] : result.schemas.slice(0, 1));
      if (!name) setName(form.database);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not connect.");
    } finally {
      setBusy(null);
    }
  }

  async function save() {
    setBusy("save");
    setError(null);
    try {
      await api.createConnection({ ...form, name: name.trim() || form.database, schemas: chosen, notes });
      setForm(EMPTY);
      setName("");
      setNotes("");
      setSchemas(null);
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Connect a Postgres database</CardTitle>
        <CardDescription>
          The password is encrypted and never shown again. Use a user that can only read; one that can change data is
          refused.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <form
          className="grid gap-3 sm:grid-cols-6"
          onSubmit={(e) => {
            e.preventDefault();
            void test();
          }}
        >
          <Field label="Host" className="sm:col-span-4">
            <Input value={form.host} onChange={set("host")} placeholder="ep-example.aws.neon.tech" required />
          </Field>
          <Field label="Port" className="sm:col-span-2">
            <Input type="number" value={form.port} onChange={set("port")} min={1} max={65535} required />
          </Field>
          <Field label="Database" className="sm:col-span-2">
            <Input value={form.database} onChange={set("database")} required />
          </Field>
          <Field label="User" className="sm:col-span-2">
            <Input value={form.user} onChange={set("user")} autoComplete="off" required />
          </Field>
          <Field label="Password" className="sm:col-span-2">
            <Input type="password" value={form.password} onChange={set("password")} autoComplete="new-password" />
          </Field>
          <Field label="SSL" className="sm:col-span-2">
            <select
              className="border-input bg-background h-9 w-full rounded-md border px-2 text-sm"
              value={form.sslmode}
              onChange={set("sslmode")}
            >
              {sslmodes.map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          </Field>
          <div className="flex items-end sm:col-span-4">
            <Button type="submit" variant="outline" disabled={busy !== null}>
              {busy === "test" && <Loader2 className="size-4 animate-spin" />} Test connection
            </Button>
          </div>
        </form>

        {error && (
          <p role="alert" className="text-destructive text-sm">
            {error}
          </p>
        )}

        {schemas && (
          <div className="space-y-3 rounded-lg border p-3">
            <p className="flex items-center gap-2 text-sm font-medium">
              <Check className="size-4 text-[var(--chart-1)]" aria-hidden /> Connected, and the user is read-only.
            </p>
            {schemas.length === 0 ? (
              <p className="text-sm">This user cannot see any schemas. Grant it USAGE on a schema first.</p>
            ) : (
              <fieldset>
                <legend className="mb-1 text-sm">Schemas the model may query</legend>
                <div className="flex flex-wrap gap-x-4 gap-y-1">
                  {schemas.map((s) => (
                    <label key={s} className="flex items-center gap-1.5 font-mono text-sm">
                      <input
                        type="checkbox"
                        checked={chosen.includes(s)}
                        onChange={(e) => setChosen(e.target.checked ? [...chosen, s] : chosen.filter((x) => x !== s))}
                      />
                      {s}
                    </label>
                  ))}
                </div>
              </fieldset>
            )}
            <Field label="Name">
              <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
            </Field>
            <Field label="Notes for the model (optional)">
              <Textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                maxLength={4000}
                rows={2}
                placeholder="e.g. Amounts are in USD cents. The fiscal year starts in April."
              />
            </Field>
            <Button onClick={save} disabled={busy !== null || chosen.length === 0}>
              {busy === "save" && <Loader2 className="size-4 animate-spin" />} Save database
            </Button>
          </div>
        )}

        <ReadOnlyHelp sql={readOnlySql} />
      </CardContent>
    </Card>
  );
}

function Field({ label, className, children }: { label: string; className?: string; children: React.ReactElement }) {
  return (
    <Label className={`flex flex-col items-stretch gap-1.5 ${className ?? ""}`}>
      <span>{label}</span>
      {children}
    </Label>
  );
}

function ReadOnlyHelp({ sql }: { sql: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <details className="rounded-lg border p-3 text-sm">
      <summary className="cursor-pointer font-medium">How to create a read-only user</summary>
      <p className="text-muted-foreground mt-2">
        Run this as the database owner, with your own password, database and schema names. The app adds its own
        safety checks too, but a read-only user means nothing can change your data even if they all failed.
      </p>
      <div className="relative mt-2">
        <pre className="bg-muted overflow-x-auto rounded-md p-3 pr-12 font-mono text-xs">{sql}</pre>
        <Button
          variant="ghost"
          size="icon"
          className="absolute top-1 right-1 size-8"
          aria-label="Copy SQL"
          onClick={async () => {
            await navigator.clipboard.writeText(sql);
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          }}
        >
          {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
        </Button>
      </div>
    </details>
  );
}

/** Notes and privacy switches for one of the user's databases. */
function ConnectionSettings({ connection, onSaved }: { connection: DbConnection; onSaved: () => void }) {
  const [notes, setNotes] = useState(connection.notes);
  const [samples, setSamples] = useState(connection.send_samples);
  const [summarize, setSummarize] = useState(connection.summarize);
  const [state, setState] = useState<"idle" | "saving" | "saved" | string>("idle");

  async function save() {
    setState("saving");
    try {
      await api.updateConnection(connection.id, { notes, send_samples: samples, summarize });
      setState("saved");
      onSaved();
    } catch (e) {
      setState(e instanceof Error ? e.message : "Could not save.");
    }
  }

  return (
    <details className="w-full text-sm">
      <summary className="text-muted-foreground cursor-pointer">Settings: notes for the model and privacy</summary>
      <div className="mt-3 space-y-3">
        <Label className="flex flex-col items-stretch gap-1.5">
          <span>Notes for the model</span>
          <Textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            maxLength={4000}
            rows={3}
            placeholder="e.g. Amounts are in USD cents. The fiscal year starts in April. 'Active' means logged in within 30 days."
          />
        </Label>
        <fieldset className="space-y-1.5">
          <legend className="mb-1 font-medium">What is sent to the language model</legend>
          <p className="text-muted-foreground text-xs">
            The table and column names and descriptions are always sent, so it can write SQL. Your password and the
            rest of your data are never sent.
          </p>
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={samples} onChange={(e) => setSamples(e.target.checked)} />
            <span>
              Common values of short text columns and number and date ranges, from Postgres statistics. Helps it filter
              correctly (for example <code>status = &apos;shipped&apos;</code>).
            </span>
          </label>
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-1"
              checked={summarize}
              onChange={(e) => setSummarize(e.target.checked)}
            />
            <span>Up to 20 result rows, to write a one-line summary. Off: you get the table, chart and SQL only.</span>
          </label>
        </fieldset>
        <div className="flex items-center gap-3">
          <Button size="sm" onClick={save} disabled={state === "saving"}>
            {state === "saving" && <Loader2 className="size-4 animate-spin" />} Save settings
          </Button>
          {state === "saved" && <span role="status">Saved.</span>}
          {state !== "idle" && state !== "saving" && state !== "saved" && (
            <span role="alert" className="text-destructive">
              {state}
            </span>
          )}
        </div>
      </div>
    </details>
  );
}
