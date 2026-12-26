"""Operations: the admin page and what reaches Sentry."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.auth import limiter
from app.config import settings
from app.main import app, scrub
from tests.test_api import ask


@pytest.fixture(autouse=True)
def fresh_limits() -> None:
    limiter.buckets.clear()


def register() -> tuple[TestClient, str]:
    client, email = TestClient(app), f"ops-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/auth/register", json={"email": email, "password": "correct horse"}).status_code == 201
    return client, email


def test_admin_stats_only_for_admins(monkeypatch: pytest.MonkeyPatch) -> None:
    client, email = register()
    assert client.get("/admin/stats").status_code == 404
    assert client.get("/auth/me").json()["is_admin"] is False

    monkeypatch.setattr(settings, "admin_emails", f"someone@example.com, {email.upper()}")
    assert client.get("/auth/me").json()["is_admin"] is True
    conversation = client.post("/conversations", json={}).json()
    ask(client, conversation["id"], "How many loans are 90+ days overdue?")
    stats = client.get("/admin/stats").json()
    assert set(stats) == {"totals", "days", "outcomes_7d", "ratings_30d", "slowest_sample_queries_7d"}
    assert len(stats["days"]) == 14 and stats["days"][-1]["questions"] >= 1
    assert stats["slowest_sample_queries_7d"]

    guest = TestClient(app)
    guest.post("/auth/guest")
    assert guest.get("/admin/stats").status_code == 404


def test_sentry_events_lose_request_data_variables_and_breadcrumbs() -> None:
    event = {
        "request": {"cookies": {"session": "secret"}, "data": {"password": "hunter22"}},
        "user": {"email": "a@example.com"},
        "breadcrumbs": {"values": [{"message": "sql='SELECT secret'"}]},
        "exception": {"values": [{"type": "ValueError", "value": "boom",
                                  "stacktrace": {"frames": [{"function": "f", "vars": {"password": "hunter22"}}]}}]},
    }  # fmt: skip
    cleaned = scrub(event, {})
    assert "hunter22" not in str(cleaned) and "secret" not in str(cleaned) and "a@example.com" not in str(cleaned)
    assert cleaned["exception"]["values"][0]["value"] == "boom"


def test_health_is_503_when_a_database_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "demo_reader_password", "wrong-password-for-this-test")
    response = TestClient(app).get("/health")
    assert response.status_code == 503 and response.json() == {"app_db": "ok", "demo_db": "unavailable"}
