import type { Column } from "./api";

const numberFormat = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

/** Display a cell. Numbers use Indian grouping (1,00,000); everything else is shown as text. */
export function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return numberFormat.format(value);
  if (typeof value === "boolean") return value ? "true" : "false";
  return String(value);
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
