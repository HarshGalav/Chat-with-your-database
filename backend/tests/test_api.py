"""API tests: auth, conversations, streaming, edited SQL, feedback, and isolation between users."""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth import limiter
from app.config import settings
from app.llm import FakeClient
from app.main import app, get_llm
from app.models import Connection, SessionLocal

app.dependency_overrides[get_llm] = lambda: FakeClient()


def new_client(guest: bool = False) -> TestClient:
    client = TestClient(app)
    if guest:
        assert client.post("/auth/guest").status_code == 201
    else:
        email = f"user-{uuid.uuid4().hex[:10]}@example.com"
        assert client.post("/auth/register", json={"email": email, "password": "correct horse"}).status_code == 201
    return client


@pytest.fixture
def alice() -> Iterator[TestClient]:
    yield new_client()


@pytest.fixture
def bob() -> Iterator[TestClient]:
    yield new_client()


def events(body: str) -> list[tuple[str, Any]]:
    out = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def ask(client: TestClient, conversation_id: int, question: str) -> list[tuple[str, Any]]:
    response = client.post(f"/conversations/{conversation_id}/ask", json={"question": question})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return events(response.text)


# ----------------------------- auth -----------------------------


def test_register_login_logout_flow() -> None:
    client = TestClient(app)
    email = f"flow-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post("/auth/register", json={"email": email, "password": "long enough"})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/auth/me").json()["email"] == email
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/login", json={"email": email, "password": "wrong password"}).status_code == 401
    assert client.post("/auth/login", json={"email": email.upper(), "password": "long enough"}).status_code == 200
    assert client.get("/auth/me").status_code == 200


def test_passwords_are_hashed_not_stored() -> None:
    from sqlalchemy import select

    from app.models import SessionLocal, User

    email = f"hash-{uuid.uuid4().hex[:8]}@example.com"
    TestClient(app).post("/auth/register", json={"email": email, "password": "plain text secret"})
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
    assert user is not None and user.password_hash is not None
    assert user.password_hash.startswith("$argon2id$") and "plain text secret" not in user.password_hash


def test_duplicate_email_and_short_password_rejected(alice: TestClient) -> None:
    email = alice.get("/auth/me").json()["email"]
    assert TestClient(app).post("/auth/register", json={"email": email, "password": "another one"}).status_code == 409
    assert (
        TestClient(app).post("/auth/register", json={"email": "x@example.com", "password": "short"}).status_code == 422
    )


def test_guest_account_works_and_cannot_log_in_with_a_password() -> None:
    client = new_client(guest=True)
    me = client.get("/auth/me").json()
    assert me["is_guest"] and me["email"].endswith("@guest.local")
    login = TestClient(app).post("/auth/login", json={"email": me["email"], "password": "not-a-real-password"})
    assert login.status_code == 401


def test_requests_without_a_session_are_rejected() -> None:
    client = TestClient(app)
    for method, path in [("get", "/conversations"), ("get", "/history"), ("get", "/schema"), ("post", "/query/run")]:
        assert getattr(client, method)(path).status_code in (401, 422)
    assert client.get("/conversations").status_code == 401


def test_cross_site_origin_is_refused(alice: TestClient) -> None:
    response = alice.post("/conversations", json={}, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    ok = alice.post("/conversations", json={}, headers={"Origin": settings.allowed_origins.split(",")[0]})
    assert ok.status_code == 201


# ----------------------------- asking -----------------------------


def test_ask_streams_stages_then_result_and_saves_messages(alice: TestClient) -> None:
    conversation = alice.post("/conversations", json={}).json()
    stream = ask(alice, conversation["id"], "How many loans are overdue?")
    names = [name for name, _ in stream]
    assert names[0] == "stage" and names[-2:] == ["result", "done"]
    assert [d["stage"] for n, d in stream if n == "stage"] == [
        "choosing_tables",
        "writing_sql",
        "running",
        "summarizing",
    ]
    result = stream[-2][1]
    assert result["status"] == "answered" and result["rows"] and result["chart"]["type"] == "stat"
    assert "attempts" not in result and result["message_id"]

    saved = alice.get(f"/conversations/{conversation['id']}").json()
    assert saved["title"] == "How many loans are overdue?"
    assert [m["role"] for m in saved["messages"]] == ["user", "assistant"]
    assert saved["messages"][1]["payload"]["sql"] == result["sql"]

    history = alice.get("/history").json()
    assert history[0]["question"] == "How many loans are overdue?" and history[0]["status"] == "ok"


def test_clarifying_question_is_streamed(alice: TestClient) -> None:
    conversation = alice.post("/conversations", json={}).json()
    result = ask(alice, conversation["id"], "What is the best product?")[-2][1]
    assert result["status"] == "clarify" and result["clarifying_question"]


def test_edited_sql_goes_through_the_same_validation(alice: TestClient) -> None:
    ok = alice.post("/query/run", json={"sql": "SELECT product, count(*) FROM lending.loans GROUP BY 1"})
    assert ok.status_code == 200 and ok.json()["chart"]["type"] == "bar" and "LIMIT 1001" in ok.json()["sql"]
    rejected = alice.post("/query/run", json={"sql": "DELETE FROM lending.loans"})
    assert rejected.status_code == 400 and "safety check" in rejected.json()["detail"]
    failed = alice.post("/query/run", json={"sql": "SELECT nope FROM lending.loans"})
    assert failed.status_code == 422
    statuses = [r["status"] for r in alice.get("/history").json()[:3]]
    assert statuses == ["db_error", "rejected", "ok"]


def test_schema_lists_tables_with_comments_and_relationships(alice: TestClient) -> None:
    tables = {f"{t['schema']}.{t['name']}": t for t in alice.get("/schema").json()}
    assert len(tables) == 10
    loans = tables["lending.loans"]
    assert loans["comment"]
    borrower_col = next(c for c in loans["columns"] if c["name"] == "borrower_id")
    assert borrower_col["references"] == "lending.borrowers.borrower_id"


def test_feedback_on_own_answer(alice: TestClient) -> None:
    conversation = alice.post("/conversations", json={}).json()
    message_id = ask(alice, conversation["id"], "How many loans are overdue?")[-2][1]["message_id"]
    assert alice.post(f"/messages/{message_id}/feedback", json={"rating": -1}).json()["rating"] == -1
    assert alice.post(f"/messages/{message_id}/feedback", json={"rating": 1}).json()["rating"] == 1  # changed mind
    saved = alice.get(f"/conversations/{conversation['id']}").json()
    assert saved["messages"][1]["rating"] == 1


def test_guest_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    client = new_client(guest=True)
    codes = [client.post("/query/run", json={"sql": "SELECT 1 FROM lending.branches"}).status_code for _ in range(8)]
    assert codes[: settings.guest_asks_per_minute] == [200] * settings.guest_asks_per_minute
    assert codes[-1] == 429
    limiter.buckets.clear()


# ----------------------------- isolation between users -----------------------------


def test_users_cannot_see_or_change_each_others_conversations(alice: TestClient, bob: TestClient) -> None:
    conversation = alice.post("/conversations", json={"title": "alice's"}).json()
    cid = conversation["id"]
    assert bob.get(f"/conversations/{cid}").status_code == 404
    assert bob.delete(f"/conversations/{cid}").status_code == 404
    assert bob.post(f"/conversations/{cid}/ask", json={"question": "How many loans are overdue?"}).status_code == 404
    assert cid not in [c["id"] for c in bob.get("/conversations").json()]
    assert alice.get(f"/conversations/{cid}").status_code == 200  # still there


def test_users_cannot_see_each_others_history(alice: TestClient, bob: TestClient) -> None:
    secret_sql = f"SELECT {uuid.uuid4().int % 100000} AS alice_marker FROM lending.branches"
    alice.post("/query/run", json={"sql": secret_sql})
    assert any(r["sql"] == secret_sql for r in alice.get("/history").json())
    assert not any(r["sql"] == secret_sql for r in bob.get("/history").json())


def test_users_cannot_rate_or_reference_each_others_messages(alice: TestClient, bob: TestClient) -> None:
    conversation = alice.post("/conversations", json={}).json()
    message_id = ask(alice, conversation["id"], "How many loans are overdue?")[-2][1]["message_id"]
    assert bob.post(f"/messages/{message_id}/feedback", json={"rating": -1}).status_code == 404
    edited = {"sql": "SELECT 1 FROM lending.branches", "message_id": message_id}
    assert bob.post("/query/run", json=edited).status_code == 404
    saved = alice.get(f"/conversations/{conversation['id']}").json()
    assert saved["messages"][1]["rating"] is None


# ----------------------------- connections -----------------------------


def user_connection(client: TestClient) -> int:
    """A connection row owned by this client's user (Phase 9 adds the API that creates these)."""
    user_id = client.get("/auth/me").json()["id"]
    with SessionLocal() as db:
        connection = Connection(user_id=user_id, kind="postgres", name="mine", schemas=["public"], notes="")
        db.add(connection)
        db.commit()
        return connection.id


def test_new_conversations_use_the_sample_database_by_default(alice: TestClient) -> None:
    conversation = alice.post("/conversations", json={}).json()
    with SessionLocal() as db:
        sample_id = db.scalar(select(Connection.id).where(Connection.kind == "sample"))
    assert conversation["connection_id"] == sample_id
    assert alice.get("/schema", params={"connection_id": sample_id}).status_code == 200


def test_users_cannot_use_each_others_connections(alice: TestClient, bob: TestClient) -> None:
    connection_id = user_connection(alice)
    assert bob.post("/conversations", json={"connection_id": connection_id}).status_code == 404
    assert bob.get("/schema", params={"connection_id": connection_id}).status_code == 404
    assert bob.post("/query/run", json={"sql": "SELECT 1", "connection_id": connection_id}).status_code == 404
    # The owner can see it; this row has no stored credentials, so querying it fails cleanly.
    assert alice.post("/conversations", json={"connection_id": connection_id}).status_code == 201
    assert alice.get("/schema", params={"connection_id": connection_id}).status_code == 422


def test_unknown_connection_is_not_found(alice: TestClient) -> None:
    assert alice.post("/conversations", json={"connection_id": 999_999_999}).status_code == 404
