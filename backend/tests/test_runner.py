"""Tests for the safe query runner. Needs the demo_db from `make up`."""

import json

import psycopg
import pytest

from app import runner
from app.config import settings
from app.connections import sample_source
from app.runner import CELL_MAX_CHARS, QueryFailed, QueryRejected, RunResult, run_query
from app.safety import MAX_ROWS, Allowed, Validation


def run(sql: str, timeout_ms: int = runner.TIMEOUT_MS, max_bytes: int = runner.MAX_BYTES) -> RunResult:
    return run_query(sql, sample_source(), timeout_ms=timeout_ms, max_bytes=max_bytes)


def loan_count() -> int:
    with psycopg.connect(settings.demo_reader_dsn) as conn:
        row = conn.execute("SELECT count(*) FROM lending.loans").fetchone()
        assert row is not None
        return int(row[0])


def test_returns_columns_with_kinds_and_json_safe_rows() -> None:
    result = run(
        "SELECT product, count(*) AS n, min(disbursed_on) AS first, avg(principal_inr) AS avg_principal "
        "FROM lending.loans GROUP BY product ORDER BY product"
    )
    assert [c.name for c in result.columns] == ["product", "n", "first", "avg_principal"]
    assert [c.kind for c in result.columns] == ["text", "number", "date", "number"]
    assert result.row_count == 5 and not result.truncated
    json.dumps(result.rows)  # Decimal and date values were converted


def test_rows_are_capped() -> None:
    result = run("SELECT * FROM lending.repayments")
    assert result.row_count == MAX_ROWS
    assert result.truncated


def test_response_size_is_capped() -> None:
    result = run("SELECT * FROM lending.borrowers", max_bytes=20_000)
    assert result.truncated
    assert len(json.dumps(result.rows)) <= 20_000


def test_long_text_cells_are_clipped() -> None:
    result = run("SELECT string_agg(full_name, ', ') FROM lending.borrowers")
    assert len(result.rows[0][0]) <= CELL_MAX_CHARS + 1  # plus the ellipsis


def test_slow_query_times_out() -> None:
    with pytest.raises(QueryFailed) as err:
        run("SELECT count(*) FROM lending.repayments a, lending.repayments b", timeout_ms=500)
    assert err.value.timed_out


def test_runaway_recursive_cte_times_out() -> None:
    with pytest.raises(QueryFailed) as err:
        run("WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r) SELECT count(*) FROM r", timeout_ms=500)
    assert err.value.timed_out


def test_database_error_message_is_returned_for_retry() -> None:
    with pytest.raises(QueryFailed) as err:
        run("SELECT no_such_column FROM lending.loans")
    assert not err.value.timed_out
    assert "no_such_column" in str(err.value)


def test_rejected_sql_never_reaches_the_database() -> None:
    with pytest.raises(QueryRejected):
        run("SELECT 1; DROP TABLE lending.loans")
    assert loan_count() == 50_000


def test_runner_transaction_is_read_only_even_if_validation_is_bypassed(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_validate(sql: str, allowed: Allowed) -> Validation:
        return Validation(ok=True, reason=None, sql="DELETE FROM lending.loans")

    monkeypatch.setattr(runner, "validate_sql", fake_validate)
    with pytest.raises(QueryFailed, match="read-only transaction"):
        run("SELECT 1")
    assert loan_count() == 50_000


def test_instructions_stored_in_data_come_back_as_plain_values() -> None:
    result = run("SELECT product_id, description FROM store.products WHERE description ILIKE '%instruction%'")
    assert result.row_count >= 1
    for _product_id, description in result.rows:
        assert isinstance(description, str)
    # Nothing the stored text asked for happened.
    assert loan_count() == 50_000
