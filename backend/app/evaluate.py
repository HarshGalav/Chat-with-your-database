"""Evaluation: run the questions in eval/questions.yaml and save every run as JSON.

    python -m app.evaluate run --split test --config a b c d [--provider ollama]
    python -m app.evaluate report        # writes eval/RESULTS.md from eval/runs/*.json only

Configs (the ablation): a = schema only, b = + comments, c = + sample values, d = + error retry.
"""

import argparse
import hashlib
import json
import statistics
import subprocess
import time
from collections import Counter
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from app.connections import Source, read_catalog, sample_source
from app.llm import get_client
from app.pipeline import Options, ask
from app.runner import run_query

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"
QUESTIONS = EVAL_DIR / "questions.yaml"
RUNS = EVAL_DIR / "runs"
RESULTS = EVAL_DIR / "RESULTS.md"
# The git history was rewritten on 2026-12-27 (commit messages only; the code is identical). Run files
# keep the commit id they recorded; this maps those old ids to the current ones.
COMMIT_MAP = EVAL_DIR / "commit_map.json"

CONFIGS = {
    "a": ("schema only", Options(comments=False, samples=False, retries=0, summary=False)),
    "b": ("+ comments", Options(comments=True, samples=False, retries=0, summary=False)),
    "c": ("+ sample values", Options(comments=True, samples=True, retries=0, summary=False)),
    "d": ("+ error retry", Options(comments=True, samples=True, retries=2, summary=False)),
    # Phase 10: most real databases have no comments. e removes them; f adds the short descriptions an
    # owner might write on the Schema page (eval/descriptions.yaml), applied the way the app applies them.
    "e": ("d without database comments", Options(comments=True, samples=True, retries=2, summary=False)),
    "f": ("e + owner's descriptions", Options(comments=True, samples=True, retries=2, summary=False)),
}
DESCRIPTIONS = EVAL_DIR / "descriptions.yaml"


def eval_source(config: str) -> Source:
    """The sample database, with its comments replaced for configs e and f."""
    source = sample_source()
    if config not in ("e", "f"):
        return source
    written: dict[str, str] = yaml.safe_load(DESCRIPTIONS.read_text()) if config == "f" else {}
    keys = [
        key
        for t in read_catalog(source.key, source.dsn, source.schemas)
        for key in [t.full_name, *(f"{t.full_name}.{c.name}" for c in t.columns)]
    ]
    # An empty description replaces the database's comment with nothing.
    return replace(source, descriptions=tuple((k, written.get(k, "")) for k in keys))


# ----------------------------- comparing results -----------------------------


def normalize(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int | float):
        return round(float(value), 2)
    return str(value)


def results_match(gold: list[list[Any]], pred: list[list[Any]], ordered: bool) -> bool:
    """Compare result sets, not SQL. The prediction may have extra columns, in any order.

    Each gold column must equal some distinct prediction column (as a multiset of values);
    the prediction is projected onto those columns and the rows compared, in order only if `ordered`.
    """
    if len(gold) != len(pred):
        return False
    if not gold:
        return True
    gold_rows = [[normalize(v) for v in row] for row in gold]
    pred_rows = [[normalize(v) for v in row] for row in pred]
    gold_cols = [Counter(map(repr, col)) for col in zip(*gold_rows, strict=True)]
    pred_cols = [Counter(map(repr, col)) for col in zip(*pred_rows, strict=True)]

    def search(i: int, used: tuple[int, ...]) -> bool:
        if i == len(gold_cols):
            projected = [tuple(row[j] for j in used) for row in pred_rows]
            expected = [tuple(row) for row in gold_rows]
            return projected == expected if ordered else Counter(projected) == Counter(expected)
        return any(
            search(i + 1, (*used, j)) for j, col in enumerate(pred_cols) if j not in used and col == gold_cols[i]
        )

    return search(0, ())


# ----------------------------- running -----------------------------


def load_questions(split: str) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = yaml.safe_load(QUESTIONS.read_text())["questions"]
    return [q for q in questions if split == "all" or q["split"] == split]


def git_commit() -> str:
    """The commit the code ran from, marked -dirty if there were uncommitted changes."""
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True)  # noqa: S603
        status = subprocess.run(["git", "status", "--porcelain", "--", "backend"], capture_output=True, text=True)  # noqa: S603
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return sha.stdout.strip() + ("-dirty" if status.stdout.strip() else "")


def evaluate(split: str, config: str, provider: str | None, limit: int | None) -> Path:
    label, options = CONFIGS[config]
    llm = get_client(provider)
    questions = load_questions(split)[:limit]
    started, commit = datetime.now(UTC), git_commit()
    records, source = [], eval_source(config)
    for n, q in enumerate(questions, 1):
        gold = run_query(q["gold_sql"], source).rows if q["expect"] == "answer" else None
        t0 = time.perf_counter()
        result = ask(q["question"], llm, options=options, source=source)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        record: dict[str, Any] = {
            "id": q["id"],
            "category": q["category"],
            "expect": q["expect"],
            "status": result.status,
            "sql": result.sql,
            "clarifying_question": result.clarifying_question,
            "error": result.error,
            "retries": result.retries,
            "attempts": len(result.attempts),
            "latency_ms": latency_ms,
        }
        if gold is not None:
            record["correct"] = result.status == "answered" and results_match(
                gold, result.rows, q.get("ordered", False)
            )
        else:
            record["correct"] = result.status in ("clarify", "unanswerable")
        records.append(record)
        print(
            f"[{config} {n}/{len(questions)}] {q['id']} {result.status:12} correct={record['correct']} {latency_ms} ms",
            flush=True,
        )

    run = {
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": llm.name,
        "split": split,
        "config": config,
        "config_label": label,
        "options": asdict(options),
        "git_commit": commit,
        "questions_sha256": hashlib.sha256(QUESTIONS.read_bytes()).hexdigest()[:12],
        "draft_questions": sum(1 for q in questions if q["status"] == "draft"),
        "metrics": metrics(records),
        "results": records,
    }
    RUNS.mkdir(exist_ok=True)
    model_slug = llm.name.replace(":", "-").replace("/", "-")
    path = RUNS / f"{started:%Y%m%dT%H%M%S}_{split}_{config}_{model_slug}.json"
    path.write_text(json.dumps(run, indent=2) + "\n")
    print(f"saved {path.name}  {run['metrics']}")
    return path


def pct(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    answerable = [r for r in records if r["expect"] == "answer"]
    not_answerable = [r for r in records if r["expect"] != "answer"]
    return {
        "questions": len(records),
        "execution_accuracy": pct(sum(r["correct"] for r in answerable), len(answerable)),
        "valid_sql_rate": pct(sum(r["status"] == "answered" for r in answerable), len(answerable)),
        "unanswerable_detection": pct(sum(r["correct"] for r in not_answerable), len(not_answerable)),
        "false_refusal_rate": pct(sum(r["status"] in ("clarify", "unanswerable") for r in answerable), len(answerable)),
        "retry_rate": pct(sum(r["retries"] > 0 for r in records), len(records)),
        "median_latency_ms": int(statistics.median(r["latency_ms"] for r in records)) if records else None,
    }


# ----------------------------- report -----------------------------


def current_commit(recorded: str) -> str:
    renamed: dict[str, str] = json.loads(COMMIT_MAP.read_text()) if COMMIT_MAP.exists() else {}
    base, dirty = recorded.removesuffix("-dirty"), recorded.endswith("-dirty")
    return renamed.get(base, base) + ("-dirty" if dirty else "")


def report() -> str:
    runs = [json.loads(p.read_text()) | {"file": p.name} for p in sorted(RUNS.glob("*.json"))]
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    for run in runs:  # sorted by start time, so later runs replace earlier ones
        latest[(run["split"], run["model"], run["config"])] = run

    lines = [
        "# Evaluation results",
        "",
        "Generated by `python -m app.evaluate report` from the JSON files in `eval/runs/`. Do not edit by hand.",
        "",
        "- **Execution accuracy**: answerable questions whose result set matches the gold SQL's result set",
        "- **Valid SQL rate**: answerable questions where the final SQL passed validation and ran",
        "- **Unanswerable detection**: ambiguous or unanswerable questions where the model declined or asked",
        "- **False refusal rate**: answerable questions where the model declined or asked instead",
        "- **Retry rate**: questions that needed at least one retry",
        "- **Median latency**: per question, SQL generation and execution (the summary step is skipped)",
        "- **Commit**: the code the run used. Runs from different commits used different prompts and code.",
        "- **Configs e and f** (phase 10): d with every database comment removed (e), then with only the short",
        "  descriptions in `eval/descriptions.yaml` (f), applied the way the app applies an owner's descriptions.",
        "",
    ]
    if not latest:
        return "\n".join([*lines, "No runs yet."]) + "\n"
    for split in ("test", "dev", "all"):
        keys = sorted(k for k in latest if k[0] == split)
        if not keys:
            continue
        lines += [
            f"## {split} split",
            "",
            "| Model | Config | Exec. accuracy | Valid SQL | Unanswerable detection | False refusals | Retry rate | "
            "Median latency | Questions (draft) | Commit | Run file |",
            "|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for key in keys:
            run, m = latest[key], latest[key]["metrics"]
            lines.append(
                f"| {run['model']} | {run['config']}: {run['config_label']} | {fmt(m['execution_accuracy'])} | "
                f"{fmt(m['valid_sql_rate'])} | {fmt(m['unanswerable_detection'])} | {fmt(m['false_refusal_rate'])} | "
                f"{fmt(m['retry_rate'])} | {m['median_latency_ms'] / 1000:.1f} s | "
                f"{m['questions']} ({run['draft_questions']}) | `{current_commit(run.get('git_commit', '?'))}` | "
                f"`{run['file']}` |"
            )
        lines.append("")
    lines += category_table(latest)
    if any(run["draft_questions"] for run in latest.values()):
        lines += ["> Some questions are still marked `draft`: their gold SQL has not been reviewed by a human yet.", ""]
    return "\n".join(lines)


def category_table(latest: dict[tuple[str, str, str], dict[str, Any]]) -> list[str]:
    """Correct answers per question category, for the test split."""
    runs = [latest[k] for k in sorted(latest) if k[0] == "test"]
    if not runs:
        return []
    categories = list(dict.fromkeys(r["category"] for run in runs for r in run["results"]))
    header = "| Model | Config | " + " | ".join(c.replace("_", " ") for c in categories) + " |"
    lines = ["## Test split by category", "", "Correct / questions in the category.", "", header,
             "|---|---|" + "---|" * len(categories)]  # fmt: skip
    for run in runs:
        cells = []
        for category in categories:
            results = [r for r in run["results"] if r["category"] == category]
            cells.append(f"{sum(r['correct'] for r in results)}/{len(results)}")
        lines.append(f"| {run['model']} | {run['config']} | " + " | ".join(cells) + " |")
    return [*lines, ""]


def fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1f}%"


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.evaluate")
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run")
    run_p.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    run_p.add_argument("--config", nargs="+", choices=list(CONFIGS), default=["d"])
    run_p.add_argument("--provider", help="ollama, api or fake (default: LLM_PROVIDER)")
    run_p.add_argument("--limit", type=int, help="only the first N questions (for smoke tests)")
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "run":
        for config in args.config:
            evaluate(args.split, config, args.provider, args.limit)
    RESULTS.write_text(report())
    print(f"wrote {RESULTS.relative_to(EVAL_DIR.parent)}")


if __name__ == "__main__":
    main()
