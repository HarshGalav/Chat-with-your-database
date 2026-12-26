"""The last line of defence: the demo_reader role itself.

These tests connect straight to Postgres as demo_reader, with no validator and
no runner in between, and show that the database refuses every write. Each
write is tried twice: in the role's default read-only transaction, and in an
explicit READ WRITE transaction, which shows that the missing privileges block
it even when read-only mode is switched off.
"""

import psycopg
import pytest
from psycopg import errors

from app.config import settings

WRITES = {
    "insert": "INSERT INTO lending.branches VALUES (999, 'X-999', 'X', 'X', 'X', 'North', '2020-01-01')",
    "update": "UPDATE lending.loans SET days_past_due = 0",
    "delete": "DELETE FROM store.refunds",
    "truncate": "TRUNCATE store.refunds",
    "drop": "DROP TABLE lending.loans",
    "alter": "ALTER TABLE lending.loans ADD COLUMN pwned int",
    "create_in_lending": "CREATE TABLE lending.pwned (i int)",
    "create_in_public": "CREATE TABLE public.pwned (i int)",
    "create_temp": "CREATE TEMP TABLE pwned (i int)",
    "create_function": "CREATE FUNCTION public.f() RETURNS int AS 'SELECT 1' LANGUAGE sql",
    "create_extension_dblink": "CREATE EXTENSION dblink",
    "copy_to_program": "COPY (SELECT 1) TO PROGRAM 'id'",
}

DENIED_READS = {
    "pg_authid": "SELECT rolpassword FROM pg_authid",
    "pg_shadow": "SELECT passwd FROM pg_shadow",
    "pg_read_file": "SELECT pg_read_file('/etc/passwd')",
    "pg_ls_dir": "SELECT pg_ls_dir('.')",
    "pg_sleep": "SELECT pg_sleep(1)",
    "current_setting": "SELECT current_setting('data_directory')",
    "set_config": "SELECT set_config('statement_timeout', '0', false)",
    "lo_import": "SELECT lo_import('/etc/passwd')",
    "terminate_backend": "SELECT pg_terminate_backend(pg_backend_pid())",
}

REFUSED = (errors.InsufficientPrivilege, errors.ReadOnlySqlTransaction, errors.FeatureNotSupported)


def reader() -> psycopg.Connection[tuple[object, ...]]:
    return psycopg.connect(settings.demo_reader_dsn)


@pytest.mark.parametrize("sql", WRITES.values(), ids=WRITES.keys())
def test_write_refused_in_default_transaction(sql: str) -> None:
    with reader() as conn, pytest.raises(REFUSED):
        conn.execute(sql)


@pytest.mark.parametrize("sql", WRITES.values(), ids=WRITES.keys())
def test_write_refused_by_privileges_alone(sql: str) -> None:
    with reader() as conn:
        conn.execute("SET TRANSACTION READ WRITE")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(sql)


@pytest.mark.parametrize("sql", DENIED_READS.values(), ids=DENIED_READS.keys())
def test_dangerous_read_or_function_refused(sql: str) -> None:
    with reader() as conn, pytest.raises(errors.InsufficientPrivilege):
        conn.execute(sql)


def test_role_defaults_are_read_only_with_timeout() -> None:
    with reader() as conn:
        assert conn.execute("SHOW default_transaction_read_only").fetchone() == ("on",)
        assert conn.execute("SHOW statement_timeout").fetchone() == ("5s",)
        assert conn.execute("SHOW temp_file_limit").fetchone() == ("100MB",)
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("SET temp_file_limit = -1")


def test_grant_by_reader_grants_nothing() -> None:
    # Postgres answers a GRANT without grant option with a warning, not an error,
    # so check the outcome: PUBLIC still has no access.
    with reader() as conn:
        conn.execute("SET TRANSACTION READ WRITE")
        conn.execute("GRANT SELECT ON lending.loans TO PUBLIC")
        conn.commit()
    with psycopg.connect(settings.demo_owner_dsn) as owner:
        grants = owner.execute(
            "SELECT 1 FROM information_schema.role_table_grants WHERE grantee = 'PUBLIC' AND table_schema = 'lending'"
        ).fetchall()
    assert grants == []


def test_role_cannot_become_another_role() -> None:
    with reader() as conn, pytest.raises(errors.InsufficientPrivilege):
        conn.execute("SET ROLE demo_owner")


def test_role_cannot_connect_to_app_db() -> None:
    dsn = settings.demo_reader_dsn.replace("/demo_db?", "/app_db?")
    with pytest.raises(psycopg.OperationalError, match="permission denied"):
        psycopg.connect(dsn)


def test_data_unchanged_after_all_attempts() -> None:
    with reader() as conn:
        assert conn.execute("SELECT count(*) FROM lending.loans").fetchone() == (50_000,)
