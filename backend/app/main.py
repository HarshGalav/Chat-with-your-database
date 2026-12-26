"""HTTP API. Every route that touches user data filters by the signed-in user."""

import json
import logging
import queue
import re
import threading
import uuid
from collections.abc import Awaitable, Callable, Iterator
from datetime import timedelta
from functools import lru_cache
from typing import Annotated, Any

import psycopg
import sentry_sdk
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app import account, admin
from app.account import llm_for, send_verification, use_question, user_json
from app.auth import (
    current_user,
    end_session,
    get_db,
    hash_password,
    limiter,
    start_session,
    utcnow,
    verify_password,
)
from app.chart import suggest_chart
from app.config import settings
from app.connections import (
    MAX_TABLES,
    READ_ONLY_USER_SQL,
    ConnectError,
    Source,
    allowed_sslmodes,
    credentials_dsn,
    decrypt_credentials,
    encrypt_credentials,
    inspect_database,
    load_catalog,
    read_catalog,
    sample_source,
)
from app.connections import Credentials as DbCredentials
from app.email import email_enabled
from app.llm import LLMClient, get_client
from app.models import Connection, Conversation, Feedback, Message, QueryRun, SessionLocal, User
from app.pipeline import AskResult, Turn, ask, pick_examples
from app.runner import QueryFailed, QueryRejected, run_query

logging.basicConfig(level=logging.INFO)


def scrub(event: Any, hint: Any) -> Any:
    """What reaches Sentry: the error and its stack, never request data, local variables or log breadcrumbs,
    which could hold cookies, passwords, SQL or result rows. The error message itself is kept."""
    event.pop("request", None)
    event.pop("user", None)
    event.pop("breadcrumbs", None)
    for exception in (event.get("exception") or {}).get("values", []):
        for frame in (exception.get("stacktrace") or {}).get("frames", []):
            frame.pop("vars", None)
    return event


if settings.sentry_dsn:
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.sentry_environment,
        traces_sample_rate=0,
        max_request_body_size="never",
        data_collection={"user_info": False, "stack_frame_variables": False, "database_query_data": False},
        before_send=scrub,
    )

app = FastAPI(title="Chat with your database")
app.include_router(account.router)
app.include_router(admin.router)

Db = Annotated[DbSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(current_user)]
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NEW_TITLE = "New conversation"


@lru_cache(maxsize=1)
def get_llm() -> LLMClient:
    return get_client()


Llm = Annotated[LLMClient, Depends(get_llm)]


@app.middleware("http")
async def check_origin(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """CSRF defence on top of SameSite=Lax cookies: browsers send Origin on cross-site requests."""
    origin = request.headers.get("origin")
    allowed = {o.strip() for o in settings.allowed_origins.split(",")}
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin not in allowed:
        return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
    return await call_next(request)


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    """200 when both databases answer, else 503, so uptime monitors and Render notice."""
    status = {}
    for name, dsn in [("app_db", settings.app_dsn), ("demo_db", settings.demo_reader_dsn)]:
        try:
            with psycopg.connect(dsn, connect_timeout=3) as conn:
                conn.execute("SELECT 1")
            status[name] = "ok"
        except psycopg.Error:
            status[name] = "unavailable"
    if "unavailable" in status.values():
        response.status_code = 503
    return status


# ----------------------------- auth -----------------------------


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=8, max_length=128)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@app.post("/auth/register", status_code=201)
def register(body: Credentials, request: Request, response: Response, db: Db) -> dict[str, Any]:
    email = body.email.strip().lower()
    limiter.check(f"auth:{client_ip(request)}:{email}", settings.auth_per_minute)
    if not EMAIL.match(email) or email.endswith("@guest.local"):
        raise HTTPException(422, "Enter a valid email address")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:  # two sign-ups with the same email at the same moment
        raise HTTPException(409, "An account with this email already exists") from None
    start_session(db, user, response)
    send_verification(db, user)
    return user_json(user)


@app.post("/auth/login")
def login(body: Credentials, request: Request, response: Response, db: Db) -> dict[str, Any]:
    email = body.email.strip().lower()
    limiter.check(f"auth:{client_ip(request)}:{email}", settings.auth_per_minute)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(user.password_hash if user else None, body.password) or user is None:
        raise HTTPException(401, "Invalid email or password")
    start_session(db, user, response)
    return user_json(user)


@app.post("/auth/guest", status_code=201)
def guest(request: Request, response: Response, db: Db) -> dict[str, Any]:
    """'Try the demo': a throwaway account with its own conversations, deleted after 24 hours."""
    limiter.check(f"guest:{client_ip(request)}", settings.guests_per_minute)
    db.execute(delete(User).where(User.is_guest, User.created_at < func.now() - timedelta(hours=24)))
    user = User(email=f"guest-{uuid.uuid4().hex[:12]}@guest.local", password_hash=None, is_guest=True)
    db.add(user)
    db.flush()
    start_session(db, user, response)
    return user_json(user)


@app.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Db) -> None:
    end_session(db, request, response)


@app.get("/auth/me")
def me(user: CurrentUser) -> dict[str, Any]:
    return user_json(user)


# ----------------------------- connections -----------------------------


def visible_connection(db: DbSession, connection_id: int | None, user: User) -> Connection:
    """The sample database (the default), or one of the user's own connections. Anyone else's is a 404."""
    if connection_id is None:
        query = select(Connection).where(Connection.kind == "sample")
    else:
        query = select(Connection).where(
            Connection.id == connection_id, or_(Connection.kind == "sample", Connection.user_id == user.id)
        )
    connection = db.scalar(query)
    if connection is None:
        raise HTTPException(404, "Connection not found")
    return connection


def source_for(connection: Connection) -> Source:
    """What the pipeline needs to query a connection. Checks the host again on every use (DNS may change)."""
    if connection.kind == "sample":
        return sample_source()
    try:
        dsn = credentials_dsn(decrypt_credentials(connection.credentials_encrypted or ""))
    except ConnectError as e:
        raise HTTPException(422, str(e)) from e
    return Source(
        key=f"connection-{connection.id}-{connection.refreshed_at}",
        dsn=dsn,
        schemas=tuple(connection.schemas),
        notes=connection.notes,
        descriptions=tuple(sorted(connection.descriptions.items())),
        hidden=frozenset(connection.hidden),
        samples=connection.send_samples,
        summarize=connection.summarize,
    )


def connection_json(c: Connection) -> dict[str, Any]:
    """Never includes the password, or any other credential besides what the owner typed as host and user."""
    details: dict[str, Any] = {}
    if c.credentials_encrypted:
        try:
            creds = decrypt_credentials(c.credentials_encrypted)
            details = {"host": creds.host, "port": creds.port, "database": creds.database, "user": creds.user}
        except ConnectError:
            details = {}
    return {
        "id": c.id,
        "kind": c.kind,
        "name": c.name,
        "schemas": c.schemas,
        "notes": c.notes,
        "send_samples": c.send_samples,
        "summarize": c.summarize,
        **details,
        "created_at": c.created_at.isoformat(),
        "refreshed_at": c.refreshed_at.isoformat() if c.refreshed_at else None,
    }


class ConnectionIn(BaseModel):
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=63)
    user: str = Field(min_length=1, max_length=63)
    password: str = Field(max_length=500)
    sslmode: str = "require"

    def credentials(self) -> DbCredentials:
        return DbCredentials(self.host.strip(), self.port, self.database, self.user, self.password, self.sslmode)


class NewConnection(ConnectionIn):
    name: str = Field(min_length=1, max_length=100)
    schemas: list[str] = Field(min_length=1, max_length=50)
    notes: str = Field(default="", max_length=4000)


def check_can_connect(user: User) -> None:
    if user.is_guest:
        raise HTTPException(403, "Create a free account to connect your own database.")
    if email_enabled() and user.email_verified_at is None:
        raise HTTPException(403, "Confirm your email address first: we sent you a link.")
    limiter.check(f"connect:{user.id}", settings.connects_per_minute)


def own_connection(db: DbSession, connection_id: int, user: User) -> Connection:
    connection = db.scalar(select(Connection).where(Connection.id == connection_id, Connection.user_id == user.id))
    if connection is None:
        raise HTTPException(404, "Connection not found")
    return connection


def check_catalog(source: Source) -> int:
    """Read the schema now, so a database that is too large or unreadable fails while connecting."""
    try:
        tables = len(load_catalog(source))
    except psycopg.Error as e:
        raise HTTPException(422, f"Could not read the schema: {str(e).splitlines()[0][:300]}") from e
    if tables == 0:
        raise HTTPException(422, "This user cannot read any tables in the chosen schemas.")
    if tables > MAX_TABLES:
        raise HTTPException(422, f"The chosen schemas have {tables} tables; choose schemas with at most {MAX_TABLES}.")
    return tables


@app.get("/connections")
def list_connections(user: CurrentUser, db: Db) -> dict[str, Any]:
    rows = db.scalars(
        select(Connection)
        .where(or_(Connection.kind == "sample", Connection.user_id == user.id))
        .order_by(Connection.user_id.is_not(None), Connection.id)
    ).all()
    return {
        "connections": [connection_json(c) for c in rows],
        "can_connect": bool(settings.connection_encryption_key) and not user.is_guest,
        "sslmodes": list(allowed_sslmodes()),
        "read_only_sql": READ_ONLY_USER_SQL,
    }


@app.post("/connections/test")
def test_connection(body: ConnectionIn, user: CurrentUser) -> dict[str, Any]:
    """Check the address and that the login is read-only, and list the schemas it can see. Saves nothing."""
    check_can_connect(user)
    try:
        schemas = inspect_database(credentials_dsn(body.credentials()))
    except ConnectError as e:
        raise HTTPException(422, str(e)) from e
    return {"schemas": schemas}


@app.post("/connections", status_code=201)
def create_connection(body: NewConnection, user: CurrentUser, db: Db) -> dict[str, Any]:
    check_can_connect(user)
    count = db.scalar(select(func.count()).select_from(Connection).where(Connection.user_id == user.id)) or 0
    if count >= settings.max_connections_per_user:
        raise HTTPException(422, f"You can connect up to {settings.max_connections_per_user} databases.")
    try:
        visible = inspect_database(credentials_dsn(body.credentials()))
        encrypted = encrypt_credentials(body.credentials())
    except ConnectError as e:
        raise HTTPException(422, str(e)) from e
    unknown = [s for s in body.schemas if s not in visible]
    if unknown:
        raise HTTPException(422, f"This user cannot see the schema {unknown[0]}.")
    connection = Connection(
        user_id=user.id,
        kind="postgres",
        name=body.name.strip(),
        credentials_encrypted=encrypted,
        schemas=body.schemas,
        notes=body.notes,
        refreshed_at=utcnow(),
    )
    check_catalog(
        Source(f"new-{uuid.uuid4().hex}", credentials_dsn(body.credentials()), tuple(body.schemas), notes=body.notes)
    )
    db.add(connection)
    db.commit()
    return connection_json(connection)


class ConnectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    notes: str | None = Field(default=None, max_length=4000)
    send_samples: bool | None = None
    summarize: bool | None = None
    # Merged into the stored descriptions; an empty text removes one. Keys: "schema.table[.column]".
    descriptions: dict[str, str] | None = Field(default=None, max_length=200)
    hidden: list[str] | None = Field(default=None, max_length=2000)  # replaces the stored list

    @field_validator("descriptions")
    @classmethod
    def short_descriptions(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value and any(len(k) > 200 or len(v) > 500 for k, v in value.items()):
            raise ValueError("descriptions are limited to 500 characters")
        return value


@app.patch("/connections/{connection_id}")
def update_connection(connection_id: int, body: ConnectionUpdate, user: CurrentUser, db: Db) -> dict[str, Any]:
    connection = own_connection(db, connection_id, user)
    if body.name is not None:
        connection.name = body.name.strip()
    if body.notes is not None:
        connection.notes = body.notes
    if body.send_samples is not None:
        connection.send_samples = body.send_samples
    if body.summarize is not None:
        connection.summarize = body.summarize
    if body.descriptions is not None:
        merged = {**connection.descriptions, **{k: v.strip() for k, v in body.descriptions.items()}}
        connection.descriptions = {k: v for k, v in merged.items() if v}
    if body.hidden is not None:
        connection.hidden = sorted(set(body.hidden))
    db.commit()
    return connection_json(connection)


@app.post("/connections/{connection_id}/refresh")
def refresh_connection(connection_id: int, user: CurrentUser, db: Db) -> dict[str, Any]:
    """Re-read the schema, e.g. after adding tables. A new refreshed_at is a new catalog cache key."""
    connection = own_connection(db, connection_id, user)
    limiter.check(f"connect:{user.id}", settings.connects_per_minute)
    connection.refreshed_at = utcnow()
    tables = check_catalog(source_for(connection))
    db.commit()
    return {**connection_json(connection), "tables": tables}


@app.delete("/connections/{connection_id}", status_code=204)
def delete_connection(connection_id: int, user: CurrentUser, db: Db) -> None:
    """Deletes the stored credentials and, with them, every conversation and query log about this database."""
    db.delete(own_connection(db, connection_id, user))
    db.commit()


# ----------------------------- conversations -----------------------------


def own_conversation(db: DbSession, conversation_id: int, user: User) -> Conversation:
    conversation = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if conversation is None:
        raise HTTPException(404, "Conversation not found")  # also for other users' conversations
    return conversation


class NewConversation(BaseModel):
    title: str = Field(default=NEW_TITLE, max_length=200)
    connection_id: int | None = None  # default: the sample database


def conversation_json(c: Conversation) -> dict[str, Any]:
    return {"id": c.id, "title": c.title, "connection_id": c.connection_id, "created_at": c.created_at.isoformat()}


@app.get("/conversations")
def list_conversations(user: CurrentUser, db: Db) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.id.desc())
    ).all()
    return [conversation_json(c) for c in rows]


@app.post("/conversations", status_code=201)
def create_conversation(body: NewConversation, user: CurrentUser, db: Db) -> dict[str, Any]:
    connection = visible_connection(db, body.connection_id, user)
    conversation = Conversation(user_id=user.id, connection_id=connection.id, title=body.title.strip() or NEW_TITLE)
    db.add(conversation)
    db.commit()
    return conversation_json(conversation)


@app.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: int, user: CurrentUser, db: Db) -> dict[str, Any]:
    conversation = own_conversation(db, conversation_id, user)
    messages = db.scalars(select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id)).all()
    ratings = dict(
        db.execute(
            select(Feedback.message_id, Feedback.rating).where(
                Feedback.user_id == user.id, Feedback.message_id.in_([m.id for m in messages])
            )
        ).all()
    )
    return {
        **conversation_json(conversation),
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "payload": m.payload,
                "rating": ratings.get(m.id),
                "created_at": m.created_at.isoformat(),
            }
            for m in messages
        ],
    }


@app.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: int, user: CurrentUser, db: Db) -> None:
    db.delete(own_conversation(db, conversation_id, user))
    db.commit()


# ----------------------------- asking -----------------------------


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


def history_turns(db: DbSession, conversation_id: int) -> list[Turn]:
    messages = db.scalars(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.id)).all()
    turns, question = [], None
    for m in messages:
        if m.role == "user":
            question = m.content
        elif question is not None:
            turns.append(Turn(question, (m.payload or {}).get("sql")))
            question = None
    return turns


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def save_answer(user_id: int, conversation_id: int, connection_id: int, result: AskResult) -> int:
    """Store the assistant message and one query_runs row per SQL statement tried."""
    payload = result.to_dict()
    payload.pop("attempts")
    content = result.summary or result.clarifying_question or result.error or ""
    with SessionLocal() as db:
        message = Message(conversation_id=conversation_id, role="assistant", content=content, payload=payload)
        db.add(message)
        db.flush()
        for i, attempt in enumerate(result.attempts):
            db.add(
                QueryRun(
                    user_id=user_id,
                    message_id=message.id,
                    connection_id=connection_id,
                    source="llm",
                    question=result.question,
                    sql=attempt["sql"],
                    validation_ok=attempt["validation_ok"],
                    validation_reason=attempt["reason"],
                    status=attempt["status"],
                    error=attempt["error"],
                    row_count=attempt.get("row_count"),
                    retries=i,
                    duration_ms=attempt["duration_ms"],
                )
            )
        db.commit()
        return message.id


def verified_examples(db: DbSession, connection: Connection, user: User) -> list[tuple[str, str]]:
    """(question, SQL) of the owner's answers rated 👍 on this database, newest first.

    Only for a user's own database: on the shared sample database one user's ratings would become
    part of everyone else's prompt.
    """
    if connection.kind == "sample":
        return []
    payloads = db.scalars(
        select(Message.payload)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .join(Feedback, Feedback.message_id == Message.id)
        .where(Conversation.connection_id == connection.id, Conversation.user_id == user.id, Feedback.rating == 1)
        .order_by(Message.id.desc())
        .limit(200)
    ).all()
    return [(p["question"], p["sql"]) for p in payloads if p and p.get("question") and p.get("sql")]


@app.post("/conversations/{conversation_id}/ask")
def ask_question(conversation_id: int, body: Question, user: CurrentUser, db: Db, llm: Llm) -> StreamingResponse:
    """Streams server-sent events: stage (several), then result or error, then done."""
    conversation = own_conversation(db, conversation_id, user)
    limiter.check(f"ask:{user.id}", settings.guest_asks_per_minute if user.is_guest else settings.asks_per_minute)
    connection = visible_connection(db, conversation.connection_id, user)
    use_question(db, user)
    llm = llm_for(user, llm)
    source = source_for(connection)
    history = history_turns(db, conversation.id)
    examples = pick_examples(body.question, verified_examples(db, connection, user))
    db.add(Message(conversation_id=conversation.id, role="user", content=body.question))
    if conversation.title == NEW_TITLE:
        conversation.title = body.question[:80]
    db.commit()
    user_id, conv_id, connection_id = user.id, conversation.id, connection.id

    events: queue.Queue[tuple[str, Any] | None] = queue.Queue()

    def work() -> None:
        try:
            result = ask(
                body.question,
                llm,
                history,
                on_stage=lambda s: events.put(("stage", {"stage": s})),
                source=source,
                examples=examples,
            )
            message_id = save_answer(user_id, conv_id, connection_id, result)
            payload = result.to_dict()
            payload.pop("attempts")
            events.put(("result", {**payload, "message_id": message_id}))
        except Exception:
            logging.exception("ask failed")
            events.put(("error", {"detail": "Something went wrong while answering. Please try again."}))
        finally:
            events.put(None)

    threading.Thread(target=work, daemon=True).start()

    def stream() -> Iterator[str]:
        while (item := events.get()) is not None:
            yield sse(*item)
        yield sse("done", {})

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


class EditedSql(BaseModel):
    sql: str = Field(min_length=1, max_length=10_000)
    message_id: int | None = None  # the answer being edited; its conversation decides the database
    connection_id: int | None = None  # used when there is no message; default: the sample database


@app.post("/query/run")
def run_edited_sql(body: EditedSql, user: CurrentUser, db: Db) -> dict[str, Any]:
    """Run SQL the user edited. It goes through exactly the same validation and runner."""
    limiter.check(f"ask:{user.id}", settings.guest_asks_per_minute if user.is_guest else settings.asks_per_minute)
    connection_id = body.connection_id
    if body.message_id is not None:
        message = own_message(db, body.message_id, user)
        connection_id = db.get_one(Conversation, message.conversation_id).connection_id
    connection = visible_connection(db, connection_id, user)
    source = source_for(connection)

    def save(**fields: Any) -> None:
        db.add(
            QueryRun(
                user_id=user.id,
                message_id=body.message_id,
                connection_id=connection.id,
                source="user",
                sql=body.sql,
                **fields,
            )
        )
        db.commit()

    try:
        result = run_query(body.sql, source)
    except QueryRejected as e:
        save(validation_ok=False, validation_reason=str(e), status="rejected")
        raise HTTPException(400, f"Rejected by the safety check: {e}") from e
    except QueryFailed as e:
        save(validation_ok=True, status="timeout" if e.timed_out else "db_error", error=str(e))
        raise HTTPException(422, f"The query failed: {e}") from e
    save(validation_ok=True, status="ok", row_count=result.row_count, duration_ms=result.duration_ms)
    return {
        "sql": result.sql,
        "columns": [{"name": c.name, "kind": c.kind} for c in result.columns],
        "rows": result.rows,
        "row_count": result.row_count,
        "truncated": result.truncated,
        "chart": suggest_chart(result.columns, result.row_count),
        "duration_ms": result.duration_ms,
    }


# ----------------------------- schema, history, feedback -----------------------------


@app.get("/schema")
def schema(user: CurrentUser, db: Db, connection_id: int | None = None) -> list[dict[str, Any]]:
    """Every table the login can read, with the database's comments, the owner's descriptions and what is hidden."""
    connection = visible_connection(db, connection_id, user)
    source = source_for(connection)
    descriptions = dict(source.descriptions)
    out = []
    for t in read_catalog(source.key, source.dsn, source.schemas):
        columns = []
        for c in t.columns:
            key = f"{t.full_name}.{c.name}"
            columns.append(
                {
                    "name": c.name,
                    "type": c.type,
                    "comment": c.comment,
                    "description": descriptions.get(key, ""),
                    "hidden": key in source.hidden,
                    "references": c.references or None,
                }
            )
        out.append(
            {
                "schema": t.schema,
                "name": t.name,
                "comment": t.comment,
                "description": descriptions.get(t.full_name, ""),
                "hidden": t.full_name in source.hidden,
                "columns": columns,
            }
        )
    return out


@app.get("/history")
def history(user: CurrentUser, db: Db) -> list[dict[str, Any]]:
    runs = db.scalars(select(QueryRun).where(QueryRun.user_id == user.id).order_by(QueryRun.id.desc()).limit(200)).all()
    return [
        {
            "id": r.id,
            "source": r.source,
            "question": r.question,
            "sql": r.sql,
            "status": r.status,
            "validation_reason": r.validation_reason,
            "error": r.error,
            "row_count": r.row_count,
            "retries": r.retries,
            "duration_ms": r.duration_ms,
            "created_at": r.created_at.isoformat(),
        }
        for r in runs
    ]


def own_message(db: DbSession, message_id: int, user: User) -> Message:
    message = db.scalar(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.id == message_id, Conversation.user_id == user.id)
    )
    if message is None:
        raise HTTPException(404, "Message not found")
    return message


class Rating(BaseModel):
    rating: int = Field(ge=-1, le=1)
    comment: str | None = Field(default=None, max_length=2000)


@app.post("/messages/{message_id}/feedback")
def feedback(message_id: int, body: Rating, user: CurrentUser, db: Db) -> dict[str, Any]:
    message = own_message(db, message_id, user)
    if message.role != "assistant" or body.rating == 0:
        raise HTTPException(422, "Rate an answer with 1 or -1")
    row = db.scalar(select(Feedback).where(Feedback.message_id == message.id))
    if row is None:
        row = Feedback(user_id=user.id, message_id=message.id, rating=body.rating)
        db.add(row)
    row.rating, row.comment = body.rating, body.comment
    db.commit()
    return {"message_id": message.id, "rating": row.rating}
