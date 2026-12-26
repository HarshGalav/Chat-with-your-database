"""Command line: ask "How many loans are 90+ days overdue?" """

import argparse
import json

from app.connections import sample_source
from app.llm import get_client
from app.pipeline import Options, ask


def main() -> None:
    parser = argparse.ArgumentParser(prog="ask", description="Ask a question about the sample database.")
    parser.add_argument("question")
    parser.add_argument("--provider", help="ollama, api or fake (default: LLM_PROVIDER)")
    parser.add_argument("--no-summary", action="store_true", help="skip the summary step")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = parser.parse_args()

    result = ask(
        args.question,
        get_client(args.provider),
        options=Options(summary=not args.no_summary),
        on_stage=lambda stage: print(f"... {stage.replace('_', ' ')}", flush=True),
        source=sample_source(),
    )
    if args.json:
        print(json.dumps(result.to_dict(), indent=2, default=str))
        return

    print(f"\nstatus:  {result.status}   tables: {', '.join(result.tables)}   retries: {result.retries}")
    if result.sql:
        print(f"\nSQL:\n  {result.sql}")
    for a in result.assumptions:
        print(f"assumption: {a}")
    if result.clarifying_question:
        print(f"\nclarifying question: {result.clarifying_question}")
    if result.error:
        print(f"\nerror: {result.error}")
    if result.columns:
        names = [c["name"] for c in result.columns]
        widths = [max(len(n), *(len(str(r[i])) for r in result.rows[:20])) for i, n in enumerate(names)]
        print("\n  " + "  ".join(n.ljust(w) for n, w in zip(names, widths, strict=True)))
        for row in result.rows[:20]:
            print("  " + "  ".join(str(v).ljust(w) for v, w in zip(row, widths, strict=True)))
        more = " (truncated at the row cap)" if result.truncated else ""
        print(f"  {result.row_count} rows{more}; chart: {result.chart['type']}")
    if result.summary:
        print(f"\n{result.summary}")
    print(f"\ntimings (ms): {result.timings_ms}")


if __name__ == "__main__":
    main()
