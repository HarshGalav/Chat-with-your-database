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
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session as DbSession

from app.auth import current_user, end_session, get_db, hash_password, limiter, start_session, verify_password
from app.chart import suggest_chart
from app.config import settings
from app.connections import Source, load_catalog, sample_source
from app.llm import LLMClient, get_client
from app.models import Connection, Conversation, Feedback, Message, QueryRun, SessionLocal, User
from app.pipeline import AskResult, Turn, ask
from app.runner import QueryFailed, QueryRejected, run_query

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="Chat with your database")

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
def health() -> dict[str, str]:
    status = {}
    for name, dsn in [("app_db", settings.app_dsn), ("demo_db", settings.demo_reader_dsn)]:
        try:
            with psycopg.connect(dsn, connect_timeout=3) as conn:
                conn.execute("SELECT 1")
            status[name] = "ok"
        except psycopg.Error:
            status[name] = "unavailable"
    return status


# ----------------------------- auth -----------------------------


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=8, max_length=128)


def user_json(user: User) -> dict[str, Any]:
    return {"id": user.id, "email": user.email, "is_guest": user.is_guest}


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
    db.flush()
    start_session(db, user, response)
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
    if connection.kind == "sample":
        return sample_source()
    raise HTTPException(501, "Connecting your own database is not available yet")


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


@app.post("/conversations/{conversation_id}/ask")
def ask_question(conversation_id: int, body: Question, user: CurrentUser, db: Db, llm: Llm) -> StreamingResponse:
    """Streams server-sent events: stage (several), then result or error, then done."""
    conversation = own_conversation(db, conversation_id, user)
    limiter.check(f"ask:{user.id}", settings.guest_asks_per_minute if user.is_guest else settings.asks_per_minute)
    connection = visible_connection(db, conversation.connection_id, user)
    source = source_for(connection)
    history = history_turns(db, conversation.id)
    db.add(Message(conversation_id=conversation.id, role="user", content=body.question))
    if conversation.title == NEW_TITLE:
        conversation.title = body.question[:80]
    db.commit()
    user_id, conv_id, connection_id = user.id, conversation.id, connection.id

    events: queue.Queue[tuple[str, Any] | None] = queue.Queue()

    def work() -> None:
        try:
            result = ask(
                body.question, llm, history, on_stage=lambda s: events.put(("stage", {"stage": s})), source=source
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
    catalog = load_catalog(source_for(visible_connection(db, connection_id, user)))
    return [
        {
            "schema": t.schema,
            "name": t.name,
            "comment": t.comment,
            "columns": [
                {"name": c.name, "type": c.type, "comment": c.comment, "references": c.references or None}
                for c in t.columns
            ],
        }
        for t in catalog
    ]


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
