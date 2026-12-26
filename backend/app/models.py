"""Tables in app_db. Alembic migrations are generated from these models."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, Text, create_engine, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import settings

engine = create_engine(settings.app_dsn.replace("postgresql://", "postgresql+psycopg://", 1), pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text)  # NULL for guest accounts
    is_guest: Mapped[bool] = mapped_column(default=False)
    email_verified_at: Mapped[datetime | None]
    # The user's own LLM provider, model and API key, Fernet-encrypted like connection credentials.
    llm_key_encrypted: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class EmailToken(Base):
    """A single-use link sent by email (verify the address, reset the password). Only its SHA-256 hash is stored."""

    __tablename__ = "email_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(16))  # "verify" or "reset"
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class DailyUsage(Base):
    """Questions asked per user per day, for the daily quota. Kept apart from conversations, so deleting
    a conversation does not give questions back."""

    __tablename__ = "daily_usage"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    questions: Mapped[int] = mapped_column(default=0)


class Session(Base):
    """A login. The cookie holds a random token; only its SHA-256 hash is stored, so a leaked table is useless."""

    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]


class Connection(Base):
    """A database users ask questions about: the built-in sample database, or one a user connected."""

    __tablename__ = "connections"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)  # NULL: sample
    kind: Mapped[str] = mapped_column(String(16))  # "sample" or "postgres"
    name: Mapped[str] = mapped_column(String(100))
    # Fernet-encrypted host, port, database, user, password and SSL mode. NULL for the sample database.
    credentials_encrypted: Mapped[str | None] = mapped_column(Text)
    schemas: Mapped[list[str]] = mapped_column(JSON)
    notes: Mapped[str] = mapped_column(Text, default="")  # business context for the prompts
    # The owner's own descriptions, keyed "schema.table" or "schema.table.column"; they replace the
    # database's comments in the prompt.
    descriptions: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    # "schema.table" (never queried) or "schema.table.column" (never shown to the model).
    hidden: Mapped[list[str]] = mapped_column(JSON, default=list)
    send_samples: Mapped[bool] = mapped_column(default=True)  # common values from pg_stats go to the LLM
    summarize: Mapped[bool] = mapped_column(default=True)  # up to 20 result rows go to the LLM for a summary
    refreshed_at: Mapped[datetime | None]  # when the schema was last re-read; part of the catalog cache key
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int] = mapped_column(ForeignKey("connections.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))  # "user" or "assistant"
    content: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # SQL, rows, chart, assumptions
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class QueryRun(Base):
    """Every SQL statement we considered running, generated or user-edited, and what happened."""

    __tablename__ = "query_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    message_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"))
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("connections.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(16))  # "llm" or "user"
    question: Mapped[str | None] = mapped_column(Text)
    sql: Mapped[str] = mapped_column(Text)
    validation_ok: Mapped[bool]
    validation_reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))  # ok, rejected, db_error, timeout
    error: Mapped[str | None] = mapped_column(Text)
    row_count: Mapped[int | None]
    retries: Mapped[int] = mapped_column(default=0)
    duration_ms: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class Feedback(Base):
    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), unique=True)
    rating: Mapped[int]  # 1 = thumbs up, -1 = thumbs down
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
