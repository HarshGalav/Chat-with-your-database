import type { Column } from "./api";

const numberFormat = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

const monthFormat = new Intl.DateTimeFormat("en-IN", { month: "short", year: "numeric", timeZone: "UTC" });
// ISO timestamps as the API sends them, e.g. 2024-05-01T00:00:00+00:00
const TIMESTAMP = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?$/;

/** Display a cell. Numbers use Indian grouping (1,00,000); midnight timestamps show as dates. */
export function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return numberFormat.format(value);
  if (typeof value === "boolean") return value ? "true" : "false";
  const text = String(value);
  const ts = TIMESTAMP.exec(text);
  if (ts) return ts[2] === "00:00" ? ts[1] : `${ts[1]} ${ts[2]}`;
  return text;
}

/** Chart axis label for a date: first-of-month dates (from date_trunc) read as "May 2024". */
export function formatAxisDate(value: unknown): string {
  const text = formatCell(value);
  return /^\d{4}-\d{2}-01$/.test(text) ? monthFormat.format(new Date(`${text}T00:00:00Z`)) : text;
}

export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}

/** CSV with quoting, and with formula-looking cells prefixed so spreadsheets do not run them. */
export function toCsv(columns: Column[], rows: unknown[][]): string {
  const cell = (value: unknown) => {
    let text = value === null || value === undefined ? "" : String(value);
    if (/^[=+\-@\t\r]/.test(text) && typeof value === "string") text = `'${text}`;
    return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  return [columns.map((c) => cell(c.name)), ...rows.map((row) => row.map(cell))].map((r) => r.join(",")).join("\r\n");
}

export function downloadCsv(filename: string, columns: Column[], rows: unknown[][]): void {
  const url = URL.createObjectURL(new Blob([toCsv(columns, rows)], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
