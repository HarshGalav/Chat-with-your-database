"""The databases the app answers questions about, and what it knows about each one's schema.

A Source is one database: the built-in sample database, or (later) one a user connects.
Its catalog (tables, columns, comments, foreign keys, sample values) is read from the
system catalogs and pg_stats, never by scanning the user's tables.
"""

from dataclasses import dataclass, field
from functools import lru_cache

import psycopg

from app.config import settings

MAX_CATEGORIES = 20  # a text column with at most this many distinct values is listed
MAX_SAMPLE_CHARS = 40  # longer values look like free text, which must not reach the prompt

# Allowlist for the validator: (schema, table) pairs, exactly as Postgres stores the names.
Allowed = frozenset[tuple[str, str]]


@dataclass(frozen=True)
class Source:
    key: str  # cache key for the catalog; changes when the catalog is refreshed
    dsn: str
    schemas: tuple[str, ...]
    as_of: str | None = None  # a fixed "today" for snapshot data, else the real date is used
    notes: str = ""  # business context for the prompts, e.g. the currency


SAMPLE_NOTES = "All amounts are in Indian rupees (INR): write them with ₹, never $."


def sample_source() -> Source:
    """The built-in synthetic database (lending + store), a snapshot as of 2025-06-30."""
    return Source("sample", settings.demo_reader_dsn, ("lending", "store"), as_of="2025-06-30", notes=SAMPLE_NOTES)


@dataclass
class ColumnInfo:
    name: str
    type: str
    comment: str
    samples: str = ""  # e.g. "values: gold, home" or "range: 2021-01-01 .. 2025-06-15"
    references: str = ""  # e.g. "lending.borrowers.borrower_id"


@dataclass
class TableInfo:
    schema: str
    name: str
    comment: str
    columns: list[ColumnInfo] = field(default_factory=list)

    @property
    def full_name(self) -> str:
        return f"{self.schema}.{self.name}"


# Tables, views and partitioned tables the role can read, in the chosen schemas (not the partitions themselves).
CATALOG_SQL = """
SELECT n.nspname, c.relname, obj_description(c.oid, 'pg_class'), a.attname,
       format_type(a.atttypid, a.atttypmod), col_description(c.oid, a.attnum),
       (SELECT rn.nspname || '.' || rc.relname || '.' || ra.attname
          FROM pg_constraint fk
          JOIN pg_class rc ON rc.oid = fk.confrelid
          JOIN pg_namespace rn ON rn.oid = rc.relnamespace
          JOIN pg_attribute ra ON ra.attrelid = fk.confrelid AND ra.attnum = fk.confkey[1]
         WHERE fk.contype = 'f' AND fk.conrelid = c.oid AND fk.conkey[1] = a.attnum)
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'v', 'm', 'p') AND NOT c.relispartition
  AND has_table_privilege(c.oid, 'SELECT')
ORDER BY n.nspname, c.relname, a.attnum
"""

# Statistics ANALYZE already collected: no table is scanned. The arrays come back as text[].
# n_distinct below 0 is a fraction of the rows; it is turned into an estimated count here.
STATS_SQL = """
SELECT s.schemaname, s.tablename, s.attname,
       CASE WHEN s.n_distinct >= 0 THEN s.n_distinct ELSE -s.n_distinct * greatest(c.reltuples, 0) END,
       s.most_common_vals::text::text[], s.histogram_bounds::text::text[]
FROM pg_stats s
JOIN pg_namespace n ON n.nspname = s.schemaname
JOIN pg_class c ON c.relnamespace = n.oid AND c.relname = s.tablename
WHERE s.schemaname = ANY(%s)
"""

TEXT_TYPES = ("text", "character varying", "character")
RANGE_TYPES = ("date", "timestamp", "smallint", "integer", "bigint", "numeric", "real", "double precision")


@lru_cache(maxsize=64)
def load_catalog(source: Source) -> tuple[TableInfo, ...]:
    """Tables, columns, comments, foreign keys and sample values. Cached per source."""
    tables: dict[tuple[str, str], TableInfo] = {}
    with psycopg.connect(source.dsn, connect_timeout=5) as conn:
        conn.read_only = True
        schemas = list(source.schemas)
        for schema, table, t_comment, col, col_type, c_comment, ref in conn.execute(CATALOG_SQL, [schemas]):
            info = tables.setdefault((schema, table), TableInfo(schema, table, t_comment or ""))
            info.columns.append(ColumnInfo(col, col_type, c_comment or "", references=ref or ""))
        stats = {(s, t, c): (nd, mcv, hist) for s, t, c, nd, mcv, hist in conn.execute(STATS_SQL, [schemas])}
        conn.rollback()
    for info in tables.values():
        for col in info.columns:
            nd, mcv, hist = stats.get((info.schema, info.name, col.name), (0.0, None, None))
            col.samples = sample_values(col, nd, mcv, hist)
    return tuple(tables.values())


def sample_values(col: ColumnInfo, n_distinct: float, mcv: list[str] | None, hist: list[str] | None) -> str:
    """Describe a column's values from pg_stats: the categories of a small text column, or a range."""
    # Free-text columns are never sampled: stored text must not reach the SQL-writing prompt.
    if col.comment.lower().startswith("free-text") or col.name.endswith("_id") or col.references:
        return ""
    if col.type.startswith(TEXT_TYPES):
        # Only when the most-common list holds every value: a partial list would mislead the model.
        complete = mcv is not None and 0 < n_distinct <= MAX_CATEGORIES and len(mcv) >= round(n_distinct)
        if mcv and complete and all(len(v) <= MAX_SAMPLE_CHARS for v in mcv):
            return "values: " + ", ".join(mcv)
        return ""
    if col.type.startswith(RANGE_TYPES):
        # The histogram leaves out the most common values, so the range covers both lists.
        values = [*(mcv or []), *(hist or [])]
        if values:
            numeric = not col.type.startswith(("date", "timestamp"))
            low, high = (min(values, key=float), max(values, key=float)) if numeric else (min(values), max(values))
            return f"range: {low} .. {high}"
    return ""


def allowed_tables(catalog: tuple[TableInfo, ...]) -> Allowed:
    return frozenset((t.schema, t.name) for t in catalog)
