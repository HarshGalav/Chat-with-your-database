"""Phase 1 checks: databases exist, seed data is sane, every table and column is documented."""

import psycopg
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


def query(dsn: str, sql: str) -> list[tuple[object, ...]]:
    with psycopg.connect(dsn) as conn:
        return conn.execute(sql).fetchall()


def test_health_reports_both_databases() -> None:
    assert TestClient(app).get("/health").json() == {"app_db": "ok", "demo_db": "ok"}


def test_every_table_and_column_has_a_comment() -> None:
    missing = query(
        settings.demo_owner_dsn,
        """
        SELECT c.table_schema || '.' || c.table_name || '.' || c.column_name
        FROM information_schema.columns c
        JOIN pg_class t ON t.relname = c.table_name
        JOIN pg_namespace n ON n.oid = t.relnamespace AND n.nspname = c.table_schema
        WHERE c.table_schema IN ('lending', 'store')
          AND col_description(t.oid, c.ordinal_position) IS NULL
        UNION ALL
        SELECT n.nspname || '.' || t.relname
        FROM pg_class t JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE n.nspname IN ('lending', 'store') AND t.relkind = 'r' AND obj_description(t.oid, 'pg_class') IS NULL
    """,
    )
    assert missing == []


def test_seed_sizes() -> None:
    rows = query(
        settings.demo_reader_dsn,
        """
        SELECT 'loans', count(*) FROM lending.loans UNION ALL
        SELECT 'borrowers', count(*) FROM lending.borrowers UNION ALL
        SELECT 'orders', count(*) FROM store.orders
        """,
    )
    counts = {name: n for name, n in rows}
    assert counts == {"loans": 50_000, "borrowers": 36_000, "orders": 30_000}


def test_loan_data_is_internally_consistent() -> None:
    bad = query(
        settings.demo_reader_dsn,
        """
        SELECT loan_id FROM lending.loans WHERE
             (status = 'closed' AND (outstanding_principal_inr <> 0 OR closed_on IS NULL OR days_past_due <> 0))
          OR (status <> 'closed' AND closed_on IS NOT NULL)
          OR (status IN ('defaulted', 'written_off') AND days_past_due < 90)
          OR (status = 'active' AND days_past_due >= 90)
        LIMIT 5
    """,
    )
    assert bad == []


def test_npa_rate_is_realistic() -> None:
    [(npa_pct,)] = query(
        settings.demo_reader_dsn,
        """
        SELECT round(100.0 * count(*) FILTER (WHERE days_past_due >= 90) / count(*), 1) FROM lending.loans
    """,
    )
    assert 2 <= float(str(npa_pct)) <= 12  # Indian retail gross NPA is usually low single digits
