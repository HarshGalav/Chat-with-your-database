"""Tests for the eval harness: result comparison, gold SQL and a smoke run with the fake LLM."""

import json
from pathlib import Path

import pytest

from app import evaluate
from app.connections import allowed_tables, load_catalog, sample_source
from app.evaluate import eval_source, load_questions, results_match
from app.runner import run_query
from app.safety import validate_sql


def test_identical_results_match() -> None:
    assert results_match([[1, "a"], [2, "b"]], [[1, "a"], [2, "b"]], ordered=False)


def test_row_order_ignored_unless_asked() -> None:
    gold, pred = [[1, "a"], [2, "b"]], [[2, "b"], [1, "a"]]
    assert results_match(gold, pred, ordered=False)
    assert not results_match(gold, pred, ordered=True)


def test_extra_and_reordered_columns_allowed() -> None:
    assert results_match([["gold", 10]], [[10, "gold", "extra"]], ordered=False)


def test_missing_column_or_wrong_value_fails() -> None:
    assert not results_match([["gold", 10]], [["gold"]], ordered=False)
    assert not results_match([["gold", 10]], [["gold", 11]], ordered=False)
    assert not results_match([[1]], [[1], [1]], ordered=False)


def test_numbers_compared_after_rounding_to_two_decimals() -> None:
    assert results_match([[15.08]], [[15.0812345]], ordered=False)
    assert results_match([[3215]], [[3215.0]], ordered=False)
    assert not results_match([[6.43]], [[0.0643]], ordered=False)


def test_columns_are_matched_as_a_whole_not_per_value() -> None:
    # the same values split differently across rows must not match
    assert not results_match([["a", 1], ["b", 2]], [["a", 2], ["b", 1]], ordered=False)


def test_question_file_is_well_formed() -> None:
    questions = load_questions("all")
    assert len(questions) == 80
    assert len({q["id"] for q in questions}) == 80
    assert sum(q["split"] == "dev" for q in questions) == 30
    assert sum(q["split"] == "test" for q in questions) == 50
    assert {q["expect"] for q in questions} == {"answer", "clarify", "unanswerable"}


@pytest.mark.parametrize(
    "question", [q for q in load_questions("all") if q["expect"] == "answer"], ids=lambda q: q["id"]
)
def test_gold_sql_passes_validation_and_returns_a_small_result(question: dict[str, str]) -> None:
    source = sample_source()
    assert validate_sql(question["gold_sql"], allowed_tables(load_catalog(source))).ok
    result = run_query(question["gold_sql"], source)
    assert 1 <= result.row_count <= 20


def test_smoke_run_with_fake_llm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(evaluate, "RUNS", tmp_path)
    path = evaluate.evaluate("dev", "d", provider="fake", limit=3)
    run = json.loads(path.read_text())
    assert run["model"] == "fake" and run["metrics"]["questions"] == 3
    assert run["results"][0]["id"] == "s01" and run["results"][0]["correct"]  # the fake knows this one


def test_configs_e_and_f_replace_the_database_comments() -> None:
    no_comments = {t.full_name: t for t in load_catalog(eval_source("e"))}
    assert all(not t.comment and not any(c.comment for c in t.columns) for t in no_comments.values())
    described = {t.full_name: t for t in load_catalog(eval_source("f"))}
    assert described["store.customers"].comment == "Online store customers"
    loans = {c.name: c.comment for c in described["lending.loans"].columns}
    assert loans["days_past_due"].startswith("How many days") and loans["loan_number"] == ""
    # The allowlist is the same: only the text changes.
    assert allowed_tables(tuple(no_comments.values())) == allowed_tables(load_catalog(eval_source("d")))
