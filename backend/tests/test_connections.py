"""Connecting your own database: blocked addresses, the read-only check, encrypted credentials, and isolation.

The "user database" here is the local demo_db: demo_reader is a read-only login, demo_owner owns the tables
(so it can write), and postgres is the superuser.
"""

import logging
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.auth import limiter
from app.config import settings
from app.connections import (
    ConnectError,
    Credentials,
    credentials_dsn,
    decrypt_credentials,
    encrypt_credentials,
    inspect_database,
    public_address,
)
from app.llm import FakeClient
from app.main import app, get_llm
from tests.test_api import ask, new_client


@pytest.fixture(autouse=True)
def strict(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production settings, whatever the local .env says: private hosts refused, fresh rate limits."""
    monkeypatch.setattr(settings, "allow_private_db_hosts", False)
    monkeypatch.setattr(settings, "email_log", False)  # no email: connecting needs no verified address
    monkeypatch.setattr(settings, "resend_api_key", "")
    limiter.buckets.clear()


@pytest.fixture
def key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "connection_encryption_key", Fernet.generate_key().decode())


@pytest.fixture
def local(monkeypatch: pytest.MonkeyPatch, key: None, strict: None) -> None:
    """Allow the local test database, which is on a private address."""
    monkeypatch.setattr(settings, "allow_private_db_hosts", True)


def creds(user: str = "demo_reader", password: str | None = None) -> Credentials:
    password = password if password is not None else settings.demo_reader_password
    return Credentials(settings.db_host, settings.db_port, "demo_db", user, password, "disable")


def body(user: str = "demo_reader", password: str | None = None, schemas: list[str] | None = None) -> dict[str, object]:
    c = creds(user, password)
    return {
        "host": c.host, "port": c.port, "database": c.database, "user": c.user, "password": c.password,
        "sslmode": c.sslmode, "name": "My shop", "schemas": schemas or ["store"],
    }  # fmt: skip


def superuser_password() -> str | None:
    if "POSTGRES_PASSWORD" in os.environ:
        return os.environ["POSTGRES_PASSWORD"]
    env = Path(__file__).resolve().parents[2] / ".env"
    for line in env.read_text().splitlines() if env.exists() else []:
        if line.startswith("POSTGRES_PASSWORD="):
            return line.split("=", 1)[1].strip().strip("'\"")
    return None


# ----------------------------- addresses (SSRF) -----------------------------


@pytest.mark.parametrize(
    "host",
    ["127.0.0.1", "localhost", "10.0.0.5", "192.168.1.1", "172.16.0.1", "169.254.169.254", "::1",
     "::ffff:127.0.0.1", "0.0.0.0",  # noqa: S104
    "100.64.0.1", "fd00::1", "224.0.0.1"],
)  # fmt: skip
def test_private_and_metadata_addresses_are_refused(host: str) -> None:
    with pytest.raises(ConnectError):
        public_address(host, 5432)


def test_the_apps_own_database_host_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "db_host", "ep-app-db.example.com")
    with pytest.raises(ConnectError, match="not allowed"):
        public_address("EP-APP-DB.example.com", 5432)


def test_unresolvable_host_is_refused() -> None:
    with pytest.raises(ConnectError):
        public_address("no-such-host.invalid", 5432)


def test_public_address_is_accepted() -> None:
    assert public_address("8.8.8.8", 5432) == "8.8.8.8"


def test_tls_is_required_for_outside_databases() -> None:
    with pytest.raises(ConnectError, match="SSL mode"):
        credentials_dsn(Credentials("8.8.8.8", 5432, "db", "u", "p", "disable"))


def test_dsn_pins_the_checked_address() -> None:
    dsn = credentials_dsn(Credentials("8.8.8.8", 5432, "db", "u", "p", "require"))
    assert "hostaddr=8.8.8.8" in dsn and "connect_timeout=5" in dsn


# ----------------------------- encryption -----------------------------


def test_credentials_are_encrypted(key: None) -> None:
    secret = creds(password="a-very-secret-password")  # noqa: S106
    token = encrypt_credentials(secret)
    assert "a-very-secret-password" not in token and "demo_reader" not in token
    assert decrypt_credentials(token) == secret


def test_without_a_key_connecting_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "connection_encryption_key", "")
    with pytest.raises(ConnectError):
        encrypt_credentials(creds())


def test_a_different_key_cannot_decrypt(monkeypatch: pytest.MonkeyPatch, key: None) -> None:
    token = encrypt_credentials(creds())
    monkeypatch.setattr(settings, "connection_encryption_key", Fernet.generate_key().decode())
    with pytest.raises(ConnectError):
        decrypt_credentials(token)


# ----------------------------- read-only check -----------------------------


def test_read_only_login_is_accepted(local: None) -> None:
    schemas = inspect_database(credentials_dsn(creds()))
    assert {"lending", "store"} <= set(schemas)


def test_login_that_can_write_is_refused(local: None) -> None:
    with pytest.raises(ConnectError, match="can change data"):
        inspect_database(credentials_dsn(creds("demo_owner", settings.demo_owner_password)))


def test_superuser_is_refused(local: None) -> None:
    password = superuser_password()
    if password is None:
        pytest.skip("POSTGRES_PASSWORD not available")
    with pytest.raises(ConnectError, match="administrator"):
        inspect_database(credentials_dsn(creds("postgres", password)))


def test_wrong_password_is_explained(local: None) -> None:
    with pytest.raises(ConnectError, match="wrong"):
        inspect_database(credentials_dsn(creds(password="not-the-password")))  # noqa: S106


# ----------------------------- API -----------------------------


@pytest.fixture
def alice(local: None) -> Iterator[TestClient]:
    yield new_client()


def connect(client: TestClient, **kwargs: object) -> int:
    response = client.post("/connections", json=body(**kwargs))  # type: ignore[arg-type]
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def test_connect_and_ask(alice: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    tested = alice.post("/connections/test", json=body())
    assert tested.status_code == 200 and "store" in tested.json()["schemas"]

    connection_id = connect(alice)
    listed = alice.get("/connections").json()
    assert listed["can_connect"] is True
    assert [c["kind"] for c in listed["connections"]] == ["sample", "postgres"]
    mine = listed["connections"][1]
    assert mine["user"] == "demo_reader" and mine["schemas"] == ["store"]

    schema = alice.get("/schema", params={"connection_id": connection_id}).json()
    assert {t["schema"] for t in schema} == {"store"}

    conversation = alice.post("/conversations", json={"connection_id": connection_id}).json()
    result = dict(ask(alice, conversation["id"], "How many customers are there?"))["result"]
    assert result["status"] == "answered", result

    # lending exists in this database, but was not chosen for this connection, so the validator refuses it.
    run = alice.post("/query/run", json={"sql": "SELECT count(*) FROM lending.loans", "connection_id": connection_id})
    assert run.status_code == 400 and "safety check" in run.json()["detail"]

    # The password never leaves the server: not in any response, not in the logs.
    everything = tested.text + alice.get("/connections").text + str(schema) + caplog.text
    assert settings.demo_reader_password not in everything


def test_writable_login_cannot_be_saved(alice: TestClient) -> None:
    response = alice.post("/connections", json=body("demo_owner", settings.demo_owner_password))
    assert response.status_code == 422 and "read-only" in response.json()["detail"]
    assert len(alice.get("/connections").json()["connections"]) == 1


def test_schema_the_login_cannot_see_is_refused(alice: TestClient) -> None:
    response = alice.post("/connections", json=body(schemas=["public", "no_such_schema"]))
    assert response.status_code == 422


def test_private_hosts_are_refused_through_the_api(monkeypatch: pytest.MonkeyPatch, alice: TestClient) -> None:
    monkeypatch.setattr(settings, "allow_private_db_hosts", False)
    for host in ["localhost", "169.254.169.254"]:
        payload = {**body(), "host": host, "sslmode": "require"}
        assert alice.post("/connections/test", json=payload).status_code == 422


def test_guests_cannot_connect(local: None) -> None:
    guest = new_client(guest=True)
    assert guest.post("/connections/test", json=body()).status_code == 403
    assert guest.get("/connections").json()["can_connect"] is False


def test_connection_limit(monkeypatch: pytest.MonkeyPatch, alice: TestClient) -> None:
    monkeypatch.setattr(settings, "max_connections_per_user", 1)
    connect(alice)
    assert alice.post("/connections", json=body()).status_code == 422


def test_other_users_cannot_touch_a_connection(alice: TestClient) -> None:
    connection_id = connect(alice)
    bob = new_client()
    assert [c["kind"] for c in bob.get("/connections").json()["connections"]] == ["sample"]
    assert bob.patch(f"/connections/{connection_id}", json={"name": "x"}).status_code == 404
    assert bob.post(f"/connections/{connection_id}/refresh").status_code == 404
    assert bob.delete(f"/connections/{connection_id}").status_code == 404
    assert bob.post("/conversations", json={"connection_id": connection_id}).status_code == 404


def test_rename_refresh_and_delete(alice: TestClient) -> None:
    connection_id = connect(alice)
    assert alice.patch(f"/connections/{connection_id}", json={"notes": "Amounts in USD"}).json()["notes"] == (
        "Amounts in USD"
    )
    assert alice.post(f"/connections/{connection_id}/refresh").json()["tables"] == 5
    conversation = alice.post("/conversations", json={"connection_id": connection_id}).json()
    assert alice.delete(f"/connections/{connection_id}").status_code == 204
    # Deleting the connection deletes its conversations too.
    assert alice.get(f"/conversations/{conversation['id']}").status_code == 404
    assert alice.post("/conversations", json={"connection_id": connection_id}).status_code == 404


# ----------------------------- the owner's settings (phase 10) -----------------------------


@pytest.fixture
def fake() -> Iterator[FakeClient]:
    """One fake LLM for the whole test, so the prompts it was sent can be read."""
    client = FakeClient()
    previous = app.dependency_overrides[get_llm]
    app.dependency_overrides[get_llm] = lambda: client
    yield client
    app.dependency_overrides[get_llm] = previous


def last_system_prompt(fake: FakeClient) -> str:
    """The SQL-writing prompt of the latest question (the summary prompt is a different one)."""
    prompts = [call[0]["content"] for call in fake.calls if call[0]["role"] == "system"]
    return next(p for p in reversed(prompts) if p.startswith("You turn questions"))


def test_descriptions_replace_comments_in_the_prompt(alice: TestClient, fake: FakeClient) -> None:
    connection_id = connect(alice)
    changes = {"descriptions": {"store.customers": "People who buy from us", "store.customers.city": "Where they live"}}
    assert alice.patch(f"/connections/{connection_id}", json=changes).status_code == 200

    tables = {t["name"]: t for t in alice.get("/schema", params={"connection_id": connection_id}).json()}
    assert tables["customers"]["description"] == "People who buy from us"
    assert tables["customers"]["comment"]  # the database's own comment is still shown beside it
    city = next(c for c in tables["customers"]["columns"] if c["name"] == "city")
    assert city["description"] == "Where they live"

    conversation = alice.post("/conversations", json={"connection_id": connection_id}).json()
    ask(alice, conversation["id"], "Show 20 customers with their city")
    prompt = last_system_prompt(fake)
    assert "TABLE store.customers  -- People who buy from us" in prompt and "Where they live" in prompt

    # An empty text removes a description.
    alice.patch(f"/connections/{connection_id}", json={"descriptions": {"store.customers": ""}})
    tables = {t["name"]: t for t in alice.get("/schema", params={"connection_id": connection_id}).json()}
    assert tables["customers"]["description"] == ""


def test_hidden_tables_cannot_be_queried_and_hidden_columns_stay_out_of_the_prompt(
    alice: TestClient, fake: FakeClient
) -> None:
    connection_id = connect(alice)
    hidden = ["store.refunds", "store.customers.email"]
    assert alice.patch(f"/connections/{connection_id}", json={"hidden": hidden}).status_code == 200

    run = alice.post("/query/run", json={"sql": "SELECT count(*) FROM store.refunds", "connection_id": connection_id})
    assert run.status_code == 400

    conversation = alice.post("/conversations", json={"connection_id": connection_id}).json()
    ask(alice, conversation["id"], "Show 20 customers with their city and email")
    prompt = last_system_prompt(fake)
    assert "store.refunds" not in prompt and "  email " not in prompt and "  city " in prompt

    # The schema page still lists them, marked hidden, so the owner can undo it.
    tables = {t["name"]: t for t in alice.get("/schema", params={"connection_id": connection_id}).json()}
    assert tables["refunds"]["hidden"] is True
    assert next(c for c in tables["customers"]["columns"] if c["name"] == "email")["hidden"] is True


def test_privacy_switches(alice: TestClient, fake: FakeClient) -> None:
    connection_id = connect(alice)
    conversation = alice.post("/conversations", json={"connection_id": connection_id}).json()
    result = dict(ask(alice, conversation["id"], "Show 20 customers with their city"))["result"]
    assert "values:" in last_system_prompt(fake) and result["summary"]

    settings_off = {"send_samples": False, "summarize": False}
    assert alice.patch(f"/connections/{connection_id}", json=settings_off).json()["summarize"] is False
    calls_before = len(fake.calls)
    result = dict(ask(alice, conversation["id"], "Show 20 customers with their city"))["result"]
    assert result["status"] == "answered" and result["summary"] is None and result["rows"]
    new_calls = fake.calls[calls_before:]
    assert len(new_calls) == 1  # SQL only: no summary call, so no rows were sent to the LLM
    assert "values:" not in new_calls[0][0]["content"]


def test_thumbs_up_answers_become_examples_for_that_database_only(alice: TestClient, fake: FakeClient) -> None:
    connection_id = connect(alice)
    conversation = alice.post("/conversations", json={"connection_id": connection_id}).json()
    result = dict(ask(alice, conversation["id"], "Show 20 customers with their city"))["result"]
    assert alice.post(f"/messages/{result['message_id']}/feedback", json={"rating": 1}).status_code == 200

    ask(alice, conversation["id"], "Which city do most customers live in?")
    prompt = last_system_prompt(fake)
    assert "marked as correct" in prompt and "Question: Show 20 customers with their city" in prompt

    # Not on the shared sample database, where it would leak into other users' prompts.
    sample = alice.post("/conversations", json={}).json()
    ask(alice, sample["id"], "Show 20 customers with their city")
    sample_result = dict(ask(alice, sample["id"], "Show 20 customers with their city"))["result"]
    alice.post(f"/messages/{sample_result['message_id']}/feedback", json={"rating": 1})
    ask(alice, sample["id"], "Which city do most customers live in?")
    assert "marked as correct" not in last_system_prompt(fake)


def test_the_sample_database_settings_cannot_be_changed(alice: TestClient) -> None:
    sample_id = alice.get("/connections").json()["connections"][0]["id"]
    assert alice.patch(f"/connections/{sample_id}", json={"hidden": ["store.refunds"]}).status_code == 404


def test_overlong_descriptions_are_refused(alice: TestClient) -> None:
    connection_id = connect(alice)
    response = alice.patch(f"/connections/{connection_id}", json={"descriptions": {"store.customers": "x" * 501}})
    assert response.status_code == 422
