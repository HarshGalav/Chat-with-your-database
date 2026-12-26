"""Validate SQL before it runs. Treat every input as hostile: it comes from an LLM or a user.

The SQL that runs is regenerated from the syntax tree checked here, never the raw
string, so whatever sqlglot and Postgres disagree on cannot slip through.
"""

import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

MAX_ROWS = 1000
MAX_SQL_CHARS = 10_000

# The tables a query may read: (schema, table) pairs as Postgres stores them, from the database's catalog.
Allowed = frozenset[tuple[str, str]]

# Node types that must not appear anywhere in the tree, including inside CTEs and subqueries.
FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter, exp.TruncateTable,
    exp.Copy, exp.Command, exp.Set, exp.Into, exp.Lock, exp.Transaction, exp.Commit, exp.Rollback,
    exp.Grant, exp.Revoke, exp.Use, exp.Pragma, exp.LoadData, exp.Analyze,
)  # fmt: skip

# sqlglot class names for functions it understands (e.g. date_trunc parses as TimestampTrunc).
ALLOWED_FUNCTIONS = {
    # logic and conversion
    "And", "Or", "Case", "If", "Cast", "Coalesce", "Nullif", "Greatest", "Least", "Exists", "Array",
    # aggregates
    "Count", "Sum", "Avg", "Min", "Max", "Stddev", "Variance", "PercentileCont", "PercentileDisc", "Mode",
    "GroupConcat", "ArrayAgg", "LogicalAnd", "LogicalOr",
    # window
    "RowNumber", "Rank", "DenseRank", "Ntile", "Lag", "Lead", "FirstValue", "LastValue", "PercentRank", "CumeDist",
    # dates
    "TimestampTrunc", "Extract", "DateFromParts", "TimeToStr", "StrToDate", "CurrentDate", "CurrentTimestamp",
    "JustifyInterval",
    # text
    "Lower", "Upper", "Initcap", "Length", "Substring", "Trim", "Replace", "Concat", "ConcatWs", "SplitPart",
    "Left", "Right", "StrPosition", "Pad", "RegexpReplace",
    # numbers
    "Abs", "Round", "Ceil", "Floor", "Trunc", "Sqrt", "Pow", "Exp", "Ln", "Log", "Sign", "WidthBucket", "Rand",
}  # fmt: skip
# Functions sqlglot does not model, by lowercase Postgres name.
ALLOWED_ANONYMOUS_FUNCTIONS = {"age", "date_part", "mod"}
# Postgres functions written without parentheses, which sqlglot parses as column names.
SQL_VALUE_FUNCTIONS = {"user", "current_user", "current_role", "session_user", "current_catalog", "current_schema"}
# Casts to these types can probe the system catalogs.
FORBIDDEN_TYPE_PREFIXES = ("REG", "XML")


@dataclass(frozen=True)
class Validation:
    ok: bool
    reason: str | None
    sql: str | None  # the normalized SQL to run, only when ok


def reject(reason: str) -> Validation:
    return Validation(ok=False, reason=reason, sql=None)


def pg_name(identifier: exp.Expression | None) -> str | None:
    """A name as Postgres resolves it: unquoted names fold to lower case, quoted ones are exact."""
    if not isinstance(identifier, exp.Identifier):
        return None
    return identifier.name if identifier.quoted else identifier.name.lower()


def validate_sql(sql: str, allowed: Allowed) -> Validation:
    if not sql.strip():
        return reject("empty query")
    if len(sql) > MAX_SQL_CHARS:
        return reject(f"query is longer than {MAX_SQL_CHARS} characters")
    if "\x00" in sql:
        return reject("query contains a null byte")

    try:
        parsed = sqlglot.parse(sql, read="postgres")
    except (SqlglotError, RecursionError, ValueError) as e:
        return reject(f"could not parse SQL: {str(e)[:200]}")
    statements = [s for s in parsed if s is not None and not isinstance(s, exp.Semicolon)]
    if len(statements) != 1:
        return reject(f"expected exactly one statement, found {len(statements)}")
    root = statements[0]
    if not isinstance(root, exp.Select | exp.SetOperation):
        return reject(f"only SELECT queries are allowed, got {root.key.upper()}")

    for node in root.walk():
        if isinstance(node, FORBIDDEN_NODES):
            return reject(f"{node.key.upper()} is not allowed")
        if isinstance(node, exp.Func) and isinstance(node.parent, exp.Dot):
            return reject("schema-qualified function calls are not allowed")
        if isinstance(node, exp.Anonymous) and node.name.lower() not in ALLOWED_ANONYMOUS_FUNCTIONS:
            return reject(f"function {node.name} is not allowed")
        if (
            isinstance(node, exp.Func)
            and not isinstance(node, exp.Anonymous)
            and type(node).__name__ not in ALLOWED_FUNCTIONS
        ):
            return reject(f"function {node.sql_name()} is not allowed")
        if isinstance(node, exp.DataType) and node.sql("postgres").upper().startswith(FORBIDDEN_TYPE_PREFIXES):
            return reject(f"cast to {node.sql('postgres')} is not allowed")
        if (
            isinstance(node, exp.Column)
            and not node.table
            and not node.this.quoted
            and node.name.lower() in SQL_VALUE_FUNCTIONS
        ):
            return reject(f"{node.name} is not allowed")
        if isinstance(node, exp.Fetch):
            return reject("use LIMIT instead of FETCH")

    cte_names = {cte.alias_or_name.lower() for cte in root.find_all(exp.CTE)}
    for table in root.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            return reject("table functions are not allowed in FROM")
        if table.catalog:
            return reject("cross-database references are not allowed")
        name, schema = pg_name(table.this), pg_name(table.args.get("db"))
        if not schema and name in cte_names:
            continue
        matches = [(s, t) for s, t in allowed if t == name and (schema is None or s == schema)]
        if not matches:
            return reject(f"table {table.sql('postgres')} is not allowed")
        if len(matches) > 1:
            return reject(f"table {name} exists in several schemas; qualify it, e.g. {matches[0][0]}.{name}")
        # Pin unqualified names to their schema; quote it unless Postgres would read it back unchanged.
        pinned = matches[0][0]
        table.set("db", exp.to_identifier(pinned, quoted=not re.fullmatch(r"[a-z_][a-z0-9_]*", pinned)))

    limit = root.args.get("limit")
    current = limit.expression if isinstance(limit, exp.Limit) else None
    if not (isinstance(current, exp.Literal) and current.is_int and int(current.name) <= MAX_ROWS):
        root = root.limit(MAX_ROWS + 1)  # one extra row tells the runner the result was cut off

    return Validation(ok=True, reason=None, sql=root.sql(dialect="postgres", comments=False))
