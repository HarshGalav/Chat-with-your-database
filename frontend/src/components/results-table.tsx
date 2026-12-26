import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Column } from "@/lib/api";
import { formatCell } from "@/lib/format";

/** Query results. Cell values are rendered as text (React escapes them), never as HTML. */
export function ResultsTable({ columns, rows }: { columns: Column[]; rows: unknown[][] }) {
  return (
    <div role="region" className="max-h-96 overflow-auto rounded-md border" tabIndex={0} aria-label="Query results">
      <Table>
        <TableHeader className="bg-muted/50 sticky top-0">
          <TableRow>
            {columns.map((c) => (
              <TableHead key={c.name} className={c.kind === "number" ? "text-right" : undefined}>
                {c.name}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row, i) => (
            <TableRow key={i}>
              {row.map((value, j) => (
                <TableCell
                  key={j}
                  className={columns[j]?.kind === "number" ? "text-right tabular-nums" : "max-w-80 truncate"}
                  title={typeof value === "string" ? value : undefined}
                >
                  {formatCell(value)}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
