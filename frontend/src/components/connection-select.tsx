"use client";

import { useCallback, useEffect, useState } from "react";

import { api, type DbConnection } from "@/lib/api";

const STORAGE_KEY = "connection-id";

/** The user's databases and the one they picked last, remembered across pages and visits. */
export function useConnections() {
  const [connections, setConnections] = useState<DbConnection[] | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  useEffect(() => {
    api
      .connections()
      .then(({ connections: list }) => {
        setConnections(list);
        const saved = Number(localStorage.getItem(STORAGE_KEY));
        setSelectedId(list.some((c) => c.id === saved) ? saved : (list[0]?.id ?? null));
      })
      .catch(() => setConnections([]));
  }, []);

  const select = useCallback((id: number) => {
    localStorage.setItem(STORAGE_KEY, String(id));
    setSelectedId(id);
  }, []);

  const selected = connections?.find((c) => c.id === selectedId) ?? null;
  return { connections, selected, select };
}

export function ConnectionSelect(props: {
  connections: DbConnection[] | null;
  value: number | null;
  onChange: (id: number) => void;
  disabled?: boolean;
  id?: string;
}) {
  const id = props.id ?? "connection";
  return (
    <div className="flex min-w-0 items-center gap-2">
      <label htmlFor={id} className="text-muted-foreground shrink-0 text-sm">
        Database
      </label>
      <select
        id={id}
        className="border-input bg-background h-8 min-w-0 max-w-56 truncate rounded-md border px-2 text-sm disabled:opacity-70"
        value={props.value ?? ""}
        disabled={props.disabled || !props.connections}
        onChange={(e) => props.onChange(Number(e.target.value))}
      >
        {(props.connections ?? []).map((c) => (
          <option key={c.id} value={c.id}>
            {c.name}
          </option>
        ))}
      </select>
    </div>
  );
}
