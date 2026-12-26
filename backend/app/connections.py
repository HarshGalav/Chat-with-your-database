"""The databases the app answers questions about, and what it knows about each one's schema.

A Source is one database: the built-in sample database, or one a user connected.
Its catalog (tables, columns, comments, foreign keys, sample values) is read from the
system catalogs and pg_stats, never by scanning the user's tables.

For a user's database we control nothing on the server, so before using it we check:
- where it is: only public addresses, connected to by the exact address we checked (no SSRF)
- who we are: the login must not be able to change anything
Its credentials are stored encrypted (Fernet) and never leave the server.
"""

import ipaddress
import json
import socket
from dataclasses import asdict, dataclass, field, replace
from functools import lru_cache

import psycopg
from cryptography.fernet import Fernet, InvalidToken
from psycopg.conninfo import make_conninfo

from app.config import settings

MAX_CATEGORIES = 20  # a text column with at most this many distinct values is listed
MAX_SAMPLE_CHARS = 40  # longer values look like free text, which must not reach the prompt
MAX_TABLES = 500  # more than this in the chosen schemas: ask the user to choose fewer

# Allowlist for the validator: (schema, table) pairs, exactly as Postgres stores the names.
Allowed = frozenset[tuple[str, str]]


@dataclass(frozen=True)
class Source:
    key: str  # cache key for the catalog; changes when the catalog is refreshed
    dsn: str
    schemas: tuple[str, ...]
    as_of: str | None = None  # a fixed "today" for snapshot data, else the real date is used
    notes: str = ""  # business context for the prompts, e.g. the currency
    max_concurrent: int = 2  # queries at once, so we never put real load on someone's database
    # The owner's settings, applied on top of what the database says (see load_catalog):
    descriptions: tuple[tuple[str, str], ...] = ()  # ("schema.table[.column]", text), replacing comments
    hidden: frozenset[str] = frozenset()  # "schema.table" or "schema.table.column"
    samples: bool = True  # send common values to the LLM
    summarize: bool = True  # send result rows to the LLM for a summary


SAMPLE_NOTES = "All amounts are in Indian rupees (INR): write them with ₹, never $."


def sample_source() -> Source:
    """The built-in synthetic database (lending + store), a snapshot as of 2025-06-30."""
    dsn, schemas = settings.demo_reader_dsn, ("lending", "store")
    return Source("sample", dsn, schemas, as_of="2025-06-30", notes=SAMPLE_NOTES, max_concurrent=10)


# ----------------------------- user databases -----------------------------


class ConnectError(Exception):
    """A user's database cannot be used. The message is written for its owner."""


@dataclass(frozen=True)
class Credentials:
    host: str
    port: int
    database: str
    user: str
    password: str
    sslmode: str = "require"


def fernet() -> Fernet:
    if not settings.connection_encryption_key:
        raise ConnectError("Connecting your own database is not set up on this server yet.")
    return Fernet(settings.connection_encryption_key.encode())


def encrypt_credentials(credentials: Credentials) -> str:
    return fernet().encrypt(json.dumps(asdict(credentials)).encode()).decode()


def decrypt_credentials(token: str) -> Credentials:
    try:
        return Credentials(**json.loads(fernet().decrypt(token.encode())))
    except InvalidToken as e:  # the key changed: the stored password can no longer be read
        raise ConnectError("The saved password can no longer be read. Delete and re-add this connection.") from e


def public_address(host: str, port: int) -> str:
    """Resolve the host and refuse anything that is not a public address (loopback, private, link-local,
    cloud metadata, ...), or the app's own database server. Returns the address to connect to."""
    if host.lower() == settings.db_host.lower() and not settings.allow_private_db_hosts:
        raise ConnectError("That host is not allowed.")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as e:
        raise ConnectError(f"Could not find a server called {host}.") from e
    addresses = [str(info[4][0]) for info in infos]
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped  # ::ffff:127.0.0.1 is 127.0.0.1
        if (not ip.is_global or ip.is_multicast) and not settings.allow_private_db_hosts:
            raise ConnectError(f"{host} is a private or reserved address. Only databases on the internet can be used.")
    ipv4 = [a for a in addresses if ":" not in a]
    return (ipv4 or addresses)[0]


def allowed_sslmodes() -> tuple[str, ...]:
    # Without TLS the password would cross the internet in clear text; only local development may skip it.
    return ("require", "verify-ca", "verify-full") + (("prefer", "disable") if settings.allow_private_db_hosts else ())


def credentials_dsn(credentials: Credentials) -> str:
    if credentials.sslmode not in allowed_sslmodes():
        raise ConnectError(f"SSL mode must be one of: {', '.join(allowed_sslmodes())}.")
    address = public_address(credentials.host, credentials.port)
    # hostaddr makes libpq connect to the address checked above, so DNS cannot change it in between;
    # host is still used to verify the TLS certificate and for SNI (Neon routes on it).
    return make_conninfo(
        host=credentials.host,
        hostaddr=address,
        port=str(credentials.port),
        dbname=credentials.database,
        user=credentials.user,
        password=credentials.password,
        sslmode=credentials.sslmode,
        connect_timeout="5",
        application_name="chat-with-your-database",
    )


# Roles whose members can read or write server files, run programs, or signal other sessions.
DANGEROUS_ROLES = [
    "pg_read_server_files", "pg_write_server_files", "pg_execute_server_program", "pg_signal_backend",
    "pg_write_all_data",
]  # fmt: skip

WRITABLE_SQL = """
SELECT n.nspname || '.' || c.relname
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND n.nspname <> 'information_schema' AND n.nspname NOT LIKE 'pg\\_%'
  AND (has_table_privilege(c.oid, 'INSERT') OR has_table_privilege(c.oid, 'UPDATE')
       OR has_table_privilege(c.oid, 'DELETE') OR has_table_privilege(c.oid, 'TRUNCATE'))
ORDER BY 1 LIMIT 3
"""

SCHEMAS_SQL = """
SELECT nspname FROM pg_namespace
WHERE nspname <> 'information_schema' AND nspname NOT LIKE 'pg\\_%' AND has_schema_privilege(oid, 'USAGE')
ORDER BY nspname
"""

READ_ONLY_USER_SQL = """CREATE ROLE chat_reader LOGIN PASSWORD 'choose-a-long-password';
GRANT CONNECT ON DATABASE your_database TO chat_reader;
GRANT USAGE ON SCHEMA public TO chat_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO chat_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO chat_reader;
ALTER ROLE chat_reader SET default_transaction_read_only = on;"""


def friendly_error(error: psycopg.Error) -> str:
    text = str(error)
    if "password authentication failed" in text:
        return "The user name or password is wrong."
    if "does not exist" in text:
        return "That database or user does not exist."
    if "timeout" in text.lower():
        return "The server did not answer in time. Check the host and port, and that it accepts outside connections."
    if "SSL" in text:
        return "The server's SSL setup does not match the SSL mode you chose."
    return "Could not connect: " + text.strip().splitlines()[0][:300]


def inspect_database(dsn: str) -> list[str]:
    """Check that the login is read-only and list the schemas it can see. Raises ConnectError if not usable."""
    try:
        with psycopg.connect(dsn) as conn:
            conn.read_only = True
            row = conn.execute("SELECT rolsuper, rolcreaterole FROM pg_roles WHERE rolname = current_user").fetchone()
            if row is None or row[0] or row[1]:
                raise ConnectError("This user is an administrator. Connect with a read-only user (see the SQL below).")
            roles = conn.execute(
                "SELECT rolname FROM pg_roles WHERE rolname = ANY(%s) AND pg_has_role(current_user, oid, 'MEMBER')",
                [DANGEROUS_ROLES],
            ).fetchall()
            if roles:
                raise ConnectError(f"This user is a member of {roles[0][0]}. Connect with a read-only user instead.")
            writable = [r[0] for r in conn.execute(WRITABLE_SQL)]
            if writable:
                tables = ", ".join(writable)
                raise ConnectError(f"This user can change data in {tables}. Connect with a read-only user (see below).")
            schemas = [r[0] for r in conn.execute(SCHEMAS_SQL)]
            conn.rollback()
    except psycopg.Error as e:
        raise ConnectError(friendly_error(e)) from e
    return schemas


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


def load_catalog(source: Source) -> tuple[TableInfo, ...]:
    """What the model may use: the database's catalog with the owner's settings applied.

    Hidden tables disappear, so they are also off the validator's allowlist. Hidden columns are left
    out of the prompt (the validator works per table: to make a column unreadable, revoke it in Postgres).
    """
    descriptions = dict(source.descriptions)
    out = []
    for t in read_catalog(source.key, source.dsn, source.schemas):
        if t.full_name in source.hidden:
            continue
        columns = [
            replace(
                c,
                comment=descriptions.get(f"{t.full_name}.{c.name}", c.comment),
                samples=c.samples if source.samples else "",
            )
            for c in t.columns
            if f"{t.full_name}.{c.name}" not in source.hidden
        ]
        out.append(replace(t, comment=descriptions.get(t.full_name, t.comment), columns=columns))
    return tuple(out)


@lru_cache(maxsize=64)
def read_catalog(key: str, dsn: str, schemas: tuple[str, ...]) -> tuple[TableInfo, ...]:
    """Tables, columns, comments, foreign keys and sample values, as the database has them.

    Cached by key, which changes when the owner refreshes the schema. Never mutate the result.
    """
    tables: dict[tuple[str, str], TableInfo] = {}
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        conn.read_only = True
        for schema, table, t_comment, col, col_type, c_comment, ref in conn.execute(CATALOG_SQL, [list(schemas)]):
            info = tables.setdefault((schema, table), TableInfo(schema, table, t_comment or ""))
            info.columns.append(ColumnInfo(col, col_type, c_comment or "", references=ref or ""))
        stats = {(s, t, c): (nd, mcv, hist) for s, t, c, nd, mcv, hist in conn.execute(STATS_SQL, [list(schemas)])}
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
