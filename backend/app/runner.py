"""Run SQL against a source database safely. The only way application code queries one.

Layers, each of which holds on its own:
1. validate_sql: one SELECT over the source's own tables and allowlisted functions, with a LIMIT
2. a READ ONLY transaction with a statement timeout, always rolled back
3. the database role: SELECT-only grants (demo_reader for the sample database)
Results are capped by row count, by cell length and by total size.
"""

import json
import logging
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as dt_time
from decimal import Decimal
from typing import Any

import psycopg
from psycopg import errors

from app.connections import Source, allowed_tables, load_catalog
from app.safety import MAX_ROWS, validate_sql

log = logging.getLogger("app.query")

TIMEOUT_MS = 5000
WAIT_FOR_SLOT_S = 10
MAX_BYTES = 1_000_000
CELL_MAX_CHARS = 500

NUMBER_TYPES = {"int2", "int4", "int8", "numeric", "float4", "float8"}
DATE_TYPES = {"date", "timestamp", "timestamptz"}


class QueryRejected(Exception):
    """The validator refused the SQL. It never reached the database."""


class QueryFailed(Exception):
    """The database raised an error. The message is safe to show to the LLM for a retry."""

    def __init__(self, message: str, timed_out: bool = False) -> None:
        super().__init__(message)
        self.timed_out = timed_out


@dataclass(frozen=True)
class Column:
    name: str
    kind: str  # number, date, boolean or text; used to pick a chart


@dataclass(frozen=True)
class RunResult:
    sql: str
    columns: list[Column]
    rows: list[list[Any]]
    row_count: int
    truncated: bool
    duration_ms: int


def to_json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime | date | dt_time):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if value is None or isinstance(value, bool | int | float):
        return value
    text = str(value)
    return text[:CELL_MAX_CHARS] + "…" if len(text) > CELL_MAX_CHARS else text


def column_kind(type_name: str) -> str:
    if type_name in NUMBER_TYPES:
        return "number"
    if type_name in DATE_TYPES:
        return "date"
    if type_name == "bool":
        return "boolean"
    return "text"


# At most source.max_concurrent queries at once per database (one process; see the README).
_slots: dict[str, threading.BoundedSemaphore] = {}
_slots_lock = threading.Lock()


def slot(source: Source) -> threading.BoundedSemaphore:
    with _slots_lock:
        if source.key not in _slots:
            _slots[source.key] = threading.BoundedSemaphore(source.max_concurrent)
        return _slots[source.key]


def run_query(sql: str, source: Source, timeout_ms: int = TIMEOUT_MS, max_bytes: int = MAX_BYTES) -> RunResult:
    validation = validate_sql(sql, allowed_tables(load_catalog(source)))
    log.info("validation ok=%s reason=%s sql=%r", validation.ok, validation.reason, sql[:2000])
    if not validation.ok or validation.sql is None:
        raise QueryRejected(validation.reason)

    if not slot(source).acquire(timeout=WAIT_FOR_SLOT_S):
        raise QueryFailed("the database is busy with other queries from this app; try again in a moment")
    try:
        return execute(validation.sql, source, timeout_ms, max_bytes)
    finally:
        slot(source).release()


def execute(sql: str, source: Source, timeout_ms: int, max_bytes: int) -> RunResult:
    started = time.perf_counter()
    try:
        with psycopg.connect(source.dsn, connect_timeout=5) as conn:
            conn.read_only = True  # psycopg opens the transaction with BEGIN READ ONLY
            with conn.cursor() as cur:
                cur.execute(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
                cur.execute(sql)
                raw_rows = cur.fetchmany(MAX_ROWS + 1)
                columns = []
                for col in cur.description or []:
                    info = conn.adapters.types.get(col.type_code)
                    columns.append(Column(col.name, column_kind(info.name if info else "")))
            conn.rollback()  # never commit, even though nothing could have changed
    except errors.QueryCanceled as e:
        raise QueryFailed(f"query was cancelled after {timeout_ms} ms", timed_out=True) from e
    except psycopg.Error as e:
        raise QueryFailed(e.diag.message_primary or str(e)) from e

    truncated = len(raw_rows) > MAX_ROWS
    rows: list[list[Any]] = []
    size = 2  # the surrounding [] of the JSON array
    for raw in raw_rows[:MAX_ROWS]:
        row = [to_json_value(v) for v in raw]
        size += len(json.dumps(row)) + 2  # the row plus the ", " separator
        if size > max_bytes:
            truncated = True
            break
        rows.append(row)

    duration_ms = int((time.perf_counter() - started) * 1000)
    log.info("query ran rows=%d truncated=%s duration_ms=%d", len(rows), truncated, duration_ms)
    return RunResult(sql, columns, rows, len(rows), truncated, duration_ms)
