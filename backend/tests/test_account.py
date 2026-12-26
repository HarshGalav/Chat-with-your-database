"""Accounts: email verification, password reset, export, deletion, the daily quota and your own LLM key."""

import re
import uuid
from collections.abc import Iterator
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import account
from app.auth import limiter, utcnow
from app.config import settings
from app.llm import FakeClient, OpenAICompatClient
from app.main import app
from app.models import Connection, Conversation, EmailToken, SessionLocal, User
from tests.test_api import ask

PASSWORD = "correct horse"  # noqa: S105 (test accounts)


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "resend_api_key", "")
    monkeypatch.setattr(settings, "email_log", False)
    monkeypatch.setattr(settings, "connection_encryption_key", Fernet.generate_key().decode())
    limiter.buckets.clear()


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[str, str, str]]]:
    """Email on (as with EMAIL_LOG), with sent messages captured here instead."""
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(settings, "email_log", True)
    monkeypatch.setattr(account, "send_email", lambda to, subject, text: sent.append((to, subject, text)))
    yield sent


def register(email: str | None = None) -> tuple[TestClient, str]:
    client = TestClient(app)
    email = email or f"acct-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/auth/register", json={"email": email, "password": PASSWORD}).status_code == 201
    return client, email


def link_token(text: str) -> str:
    match = re.search(r"token=([\w-]+)", text)
    assert match, text
    return match.group(1)


# ----------------------------- verification -----------------------------


def test_register_sends_a_verification_link(outbox: list[tuple[str, str, str]]) -> None:
    client, email = register()
    assert client.get("/auth/me").json()["email_verified"] is False
    to, subject, text = outbox[-1]
    assert to == email and "Confirm" in subject and "/verify?token=" in text

    token = link_token(text)
    assert TestClient(app).post("/auth/verify", json={"token": token}).json()["email_verified"] is True
    assert client.get("/auth/me").json()["email_verified"] is True
    # Single use.
    assert TestClient(app).post("/auth/verify", json={"token": token}).status_code == 400


def test_expired_and_unknown_links_are_refused(outbox: list[tuple[str, str, str]]) -> None:
    register()
    token = link_token(outbox[-1][2])
    with SessionLocal() as db:
        db.execute(update(EmailToken).values(expires_at=utcnow() - timedelta(minutes=1)))
        db.commit()
    assert TestClient(app).post("/auth/verify", json={"token": token}).status_code == 400
    assert TestClient(app).post("/auth/verify", json={"token": "x" * 43}).status_code == 400


def test_tokens_are_stored_hashed(outbox: list[tuple[str, str, str]]) -> None:
    register()
    token = link_token(outbox[-1][2])
    with SessionLocal() as db:
        stored = db.scalars(select(EmailToken.token_hash)).all()
    assert token not in stored


def test_connecting_needs_a_verified_email_when_email_is_on(outbox: list[tuple[str, str, str]]) -> None:
    client, _ = register()
    form = {"host": "localhost", "port": 5433, "database": "d", "user": "u", "password": "p", "sslmode": "require"}
    response = client.post("/connections/test", json=form)
    assert response.status_code == 403 and "Confirm your email" in response.json()["detail"]


def test_without_email_nothing_needs_verifying() -> None:
    client, _ = register()
    me = client.get("/auth/me").json()
    assert me["email_enabled"] is False
    assert client.post("/auth/forgot", json={"email": "a@example.com"}).status_code == 503


# ----------------------------- password reset -----------------------------


def test_password_reset_signs_out_everywhere(outbox: list[tuple[str, str, str]]) -> None:
    client, email = register()
    outbox.clear()
    assert TestClient(app).post("/auth/forgot", json={"email": email.upper()}).status_code == 204
    to, subject, text = outbox[-1]
    assert to == email and "Reset" in subject

    new_password = "a brand new password"  # noqa: S105
    reset = TestClient(app).post("/auth/reset", json={"token": link_token(text), "password": new_password})
    assert reset.status_code == 204
    assert client.get("/auth/me").status_code == 401  # the old session is gone
    login = TestClient(app).post("/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 401
    login = TestClient(app).post("/auth/login", json={"email": email, "password": new_password})
    assert login.status_code == 200 and login.json()["email_verified"] is True


def test_forgot_password_does_not_reveal_who_has_an_account(outbox: list[tuple[str, str, str]]) -> None:
    outbox.clear()
    response = TestClient(app).post("/auth/forgot", json={"email": "nobody-here@example.com"})
    assert response.status_code == 204 and outbox == []


def test_a_verify_link_cannot_reset_a_password(outbox: list[tuple[str, str, str]]) -> None:
    register()
    token = link_token(outbox[-1][2])
    response = TestClient(app).post("/auth/reset", json={"token": token, "password": "another password"})
    assert response.status_code == 400


# ----------------------------- export and deletion -----------------------------


def test_export_has_your_data_and_no_secrets() -> None:
    client, email = register()
    conversation = client.post("/conversations", json={}).json()
    ask(client, conversation["id"], "How many loans are 90+ days overdue?")
    client.put("/auth/llm-key", json={"provider": "groq", "model": "m", "api_key": "gsk_secret_key_12345"})

    response = client.get("/auth/export")
    assert response.status_code == 200 and "attachment" in response.headers["content-disposition"]
    data = response.json()
    assert data["account"]["email"] == email
    assert data["conversations"][0]["messages"][0]["content"] == "How many loans are 90+ days overdue?"
    assert data["query_runs"] and "gsk_secret_key_12345" not in response.text


def test_delete_account_removes_everything() -> None:
    client, email = register()
    user_id = client.get("/auth/me").json()["id"]
    conversation = client.post("/conversations", json={}).json()
    ask(client, conversation["id"], "How many loans are 90+ days overdue?")

    assert client.request("DELETE", "/auth/me", json={"password": "wrong password"}).status_code == 403
    assert client.request("DELETE", "/auth/me", json={"password": PASSWORD}).status_code == 204
    assert client.get("/auth/me").status_code == 401
    with SessionLocal() as db:
        assert db.get(User, user_id) is None
        assert db.scalar(select(func.count()).select_from(Conversation).where(Conversation.user_id == user_id)) == 0
        assert db.scalar(select(func.count()).select_from(Connection).where(Connection.user_id == user_id)) == 0
    assert TestClient(app).post("/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401


def test_guests_can_delete_without_a_password() -> None:
    guest = TestClient(app)
    guest.post("/auth/guest")
    assert guest.request("DELETE", "/auth/me", json={}).status_code == 204


# ----------------------------- daily quota -----------------------------


def test_daily_quota(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "daily_questions", 2)
    client, _ = register()
    conversation = client.post("/conversations", json={}).json()
    for _ in range(2):
        ask(client, conversation["id"], "How many loans are 90+ days overdue?")
    assert client.get("/auth/usage").json() == {"questions_today": 2, "daily_limit": 2}

    response = client.post(f"/conversations/{conversation['id']}/ask", json={"question": "Number of loans by product"})
    assert response.status_code == 429 and "today's 2 questions" in response.json()["detail"]
    # Deleting the conversation doesn't give questions back.
    client.delete(f"/conversations/{conversation['id']}")
    fresh = client.post("/conversations", json={}).json()
    assert client.post(f"/conversations/{fresh['id']}/ask", json={"question": "Hi"}).status_code == 429


def test_guests_have_a_smaller_quota(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "guest_daily_questions", 1)
    guest = TestClient(app)
    guest.post("/auth/guest")
    conversation = guest.post("/conversations", json={}).json()
    ask(guest, conversation["id"], "How many loans are 90+ days overdue?")
    response = guest.post(f"/conversations/{conversation['id']}/ask", json={"question": "Number of loans by product"})
    assert response.status_code == 429 and "free account" in response.json()["detail"]


# ----------------------------- your own LLM key -----------------------------


def test_own_llm_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "daily_questions", 0)
    client, _ = register()
    key = "gsk_my_own_secret_key"
    saved = client.put("/auth/llm-key", json={"provider": "groq", "model": "openai/gpt-oss-120b", "api_key": key})
    assert saved.json()["llm"] == {"provider": "groq", "model": "openai/gpt-oss-120b"}
    assert key not in saved.text and key not in client.get("/auth/me").text
    assert client.get("/auth/usage").json()["daily_limit"] is None  # their key lifts the quota

    with SessionLocal() as db:
        user = db.get(User, client.get("/auth/me").json()["id"])
        assert user is not None and key not in (user.llm_key_encrypted or "")
        llm = account.llm_for(user, FakeClient())
    assert isinstance(llm, OpenAICompatClient)
    assert llm.base_url == "https://api.groq.com/openai/v1" and llm.api_key == key

    assert client.delete("/auth/llm-key").json()["llm"] is None
    with SessionLocal() as db:
        user = db.get(User, client.get("/auth/me").json()["id"])
        assert user is not None and isinstance(account.llm_for(user, FakeClient()), FakeClient)


def test_own_llm_key_only_for_known_providers() -> None:
    client, _ = register()
    body = {"provider": "http://169.254.169.254", "model": "m", "api_key": "0123456789abc"}
    assert client.put("/auth/llm-key", json=body).status_code == 422
    guest = TestClient(app)
    guest.post("/auth/guest")
    assert guest.put("/auth/llm-key", json={**body, "provider": "groq"}).status_code == 403
