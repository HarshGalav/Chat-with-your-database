"""Your account: email verification, password reset, export and deletion, the daily quota, your own LLM key."""

import json
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as DbSession

from app.auth import COOKIE, current_user, get_db, hash_password, limiter, token_hash, utcnow, verify_password
from app.config import settings
from app.connections import ConnectError, decrypt_credentials, fernet
from app.email import app_url, email_enabled, send_email
from app.llm import LLMClient, OpenAICompatClient
from app.models import (
    Connection,
    Conversation,
    DailyUsage,
    EmailToken,
    Feedback,
    Message,
    QueryRun,
    Session,
    User,
)

router = APIRouter()
Db = Annotated[DbSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(current_user)]

VERIFY_LIFETIME = timedelta(hours=24)
RESET_LIFETIME = timedelta(hours=1)

# Bring-your-own-key providers: a fixed list of OpenAI-compatible endpoints, so a user can never make
# the server send requests to an address of their choosing.
PROVIDERS = {
    "groq": "https://api.groq.com/openai/v1",
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
}


def own_llm(user: User) -> dict[str, str] | None:
    """The user's provider, model and key, or None if they have not set one (or it can't be read)."""
    if not user.llm_key_encrypted:
        return None
    try:
        value: dict[str, str] = json.loads(fernet().decrypt(user.llm_key_encrypted.encode()))
    except (InvalidToken, ConnectError):
        return None
    return value


def is_admin(user: User) -> bool:
    admins = {e.strip().lower() for e in settings.admin_emails.split(",") if e.strip()}
    return not user.is_guest and user.email in admins


def user_json(user: User) -> dict[str, Any]:
    llm = own_llm(user)
    return {
        "id": user.id,
        "email": user.email,
        "is_guest": user.is_guest,
        "is_admin": is_admin(user),
        "email_verified": user.email_verified_at is not None,
        "email_enabled": email_enabled(),
        "llm": {"provider": llm["provider"], "model": llm["model"]} if llm else None,
    }


# ----------------------------- email links -----------------------------


def new_token(db: DbSession, user: User, purpose: str, lifetime: timedelta) -> str:
    """A fresh single-use token; earlier ones for the same purpose stop working."""
    token = secrets.token_urlsafe(32)
    db.execute(delete(EmailToken).where(EmailToken.user_id == user.id, EmailToken.purpose == purpose))
    db.add(EmailToken(token_hash=token_hash(token), user_id=user.id, purpose=purpose, expires_at=utcnow() + lifetime))
    db.commit()
    return token


def use_token(db: DbSession, token: str, purpose: str) -> User:
    row = db.scalar(
        select(EmailToken)
        .where(
            EmailToken.token_hash == token_hash(token),
            EmailToken.purpose == purpose,
            EmailToken.used_at.is_(None),
            EmailToken.expires_at > utcnow(),
        )
        .with_for_update()  # two clicks at once: only one wins
    )
    user = db.get(User, row.user_id) if row else None
    if row is None or user is None:
        raise HTTPException(400, "This link is invalid or has expired.")
    row.used_at = utcnow()
    return user


def send_verification(db: DbSession, user: User) -> None:
    """Email a link that confirms the address. Never fails the caller: a later resend is possible."""
    if not email_enabled() or user.is_guest or user.email_verified_at:
        return
    token = new_token(db, user, "verify", VERIFY_LIFETIME)
    try:
        send_email(
            user.email,
            "Confirm your email",
            f"Confirm your email for Chat with your database:\n\n{app_url()}/verify?token={token}\n\n"
            "The link works for 24 hours. If you didn't sign up, ignore this email.",
        )
    except Exception:
        logging.exception("verification email failed")


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


@router.post("/auth/verify")
def verify_email(body: TokenIn, db: Db) -> dict[str, Any]:
    user = use_token(db, body.token, "verify")
    user.email_verified_at = user.email_verified_at or utcnow()
    db.commit()
    return user_json(user)


@router.post("/auth/verify/resend", status_code=204)
def resend_verification(user: CurrentUser, db: Db) -> None:
    if not email_enabled():
        raise HTTPException(503, "Email is not set up on this server.")
    limiter.check(f"email:{user.id}", 2)
    send_verification(db, user)


class ForgotIn(BaseModel):
    email: str = Field(max_length=320)


@router.post("/auth/forgot", status_code=204)
def forgot_password(body: ForgotIn, request: Request, db: Db) -> None:
    """Always answers the same way, so it can't be used to find out who has an account."""
    if not email_enabled():
        raise HTTPException(503, "Password reset by email is not set up on this server.")
    email = body.email.strip().lower()
    limiter.check(f"forgot:{request.client.host if request.client else ''}:{email}", 3)
    user = db.scalar(select(User).where(User.email == email, User.is_guest.is_(False)))
    if user is None:
        return
    token = new_token(db, user, "reset", RESET_LIFETIME)
    try:
        send_email(
            user.email,
            "Reset your password",
            f"Someone asked to reset the password for this email on Chat with your database.\n\n"
            f"{app_url()}/reset?token={token}\n\nThe link works for one hour. If it wasn't you, ignore this email.",
        )
    except Exception:
        logging.exception("reset email failed")


class ResetIn(TokenIn):
    password: str = Field(min_length=8, max_length=128)


@router.post("/auth/reset", status_code=204)
def reset_password(body: ResetIn, db: Db) -> None:
    user = use_token(db, body.token, "reset")
    user.password_hash = hash_password(body.password)
    user.email_verified_at = user.email_verified_at or utcnow()  # they proved they read this inbox
    db.execute(delete(Session).where(Session.user_id == user.id))  # sign out everywhere
    db.commit()


# ----------------------------- export and deletion -----------------------------


@router.get("/auth/export")
def export_data(user: CurrentUser, db: Db) -> Response:
    """Everything stored about you, as JSON. Database passwords and your LLM key are left out."""
    connections = []
    for c in db.scalars(select(Connection).where(Connection.user_id == user.id)):
        try:
            creds = decrypt_credentials(c.credentials_encrypted or "")
            where = {"host": creds.host, "port": creds.port, "database": creds.database, "user": creds.user}
        except ConnectError:
            where = {}
        connections.append(
            {"id": c.id, "name": c.name, **where, "schemas": c.schemas, "notes": c.notes,
             "descriptions": c.descriptions, "hidden": c.hidden, "send_samples": c.send_samples,
             "summarize": c.summarize, "created_at": c.created_at.isoformat()}
        )  # fmt: skip
    conversations = []
    for conv in db.scalars(select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.id)):
        messages = db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id))
        conversations.append(
            {"id": conv.id, "title": conv.title, "connection_id": conv.connection_id,
             "created_at": conv.created_at.isoformat(),
             "messages": [{"id": m.id, "role": m.role, "content": m.content, "payload": m.payload,
                           "created_at": m.created_at.isoformat()} for m in messages]}
        )  # fmt: skip
    runs = db.scalars(select(QueryRun).where(QueryRun.user_id == user.id).order_by(QueryRun.id))
    feedback = db.scalars(select(Feedback).where(Feedback.user_id == user.id).order_by(Feedback.id))
    data = {
        "exported_at": datetime.now(UTC).isoformat(),
        "account": {"email": user.email, "created_at": user.created_at.isoformat(),
                    "email_verified": user.email_verified_at is not None},
        "connections": connections,
        "conversations": conversations,
        "query_runs": [{"id": r.id, "connection_id": r.connection_id, "source": r.source, "question": r.question,
                        "sql": r.sql, "status": r.status, "validation_reason": r.validation_reason, "error": r.error,
                        "row_count": r.row_count, "retries": r.retries, "duration_ms": r.duration_ms,
                        "created_at": r.created_at.isoformat()} for r in runs],
        "feedback": [{"message_id": f.message_id, "rating": f.rating, "created_at": f.created_at.isoformat()}
                     for f in feedback],
    }  # fmt: skip
    return Response(
        json.dumps(data, indent=2, default=str),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="chat-with-your-database-export.json"'},
    )


class DeleteIn(BaseModel):
    password: str = Field(default="", max_length=128)


@router.delete("/auth/me", status_code=204)
def delete_account(body: DeleteIn, user: CurrentUser, db: Db, response: Response) -> None:
    """Deletes the account and, through ON DELETE CASCADE, its connections, chats, query log and feedback."""
    if not user.is_guest and not verify_password(user.password_hash, body.password):
        raise HTTPException(403, "The password is wrong.")
    db.delete(user)
    db.commit()
    response.delete_cookie(COOKIE, path="/")


# ----------------------------- daily quota and your own LLM key -----------------------------


def daily_limit(user: User) -> int | None:
    if own_llm(user):
        return None  # their key, their quota
    return settings.guest_daily_questions if user.is_guest else settings.daily_questions


def questions_today(db: DbSession, user: User) -> int:
    row = db.get(DailyUsage, (user.id, utcnow().date()))
    return row.questions if row else 0


def use_question(db: DbSession, user: User) -> None:
    """Count one question against today's quota, or refuse it. Atomic, so parallel requests can't overshoot."""
    limit = daily_limit(user)
    if limit is None:
        return
    count = db.scalar(
        insert(DailyUsage)
        .values(user_id=user.id, day=utcnow().date(), questions=1)
        .on_conflict_do_update(index_elements=["user_id", "day"], set_={"questions": DailyUsage.questions + 1})
        .returning(DailyUsage.questions)
    )
    if count is None or count > limit:
        db.rollback()
        hint = "Create a free account for more." if user.is_guest else "Add your own LLM key in Account to go on."
        raise HTTPException(429, f"You've used today's {limit} questions. They reset at midnight UTC. {hint}")
    db.commit()


@router.get("/auth/usage")
def usage(user: CurrentUser, db: Db) -> dict[str, Any]:
    return {"questions_today": questions_today(db, user), "daily_limit": daily_limit(user)}


class LlmKeyIn(BaseModel):
    provider: str
    model: str = Field(min_length=1, max_length=100)
    api_key: str = Field(min_length=10, max_length=300)


@router.put("/auth/llm-key")
def set_llm_key(body: LlmKeyIn, user: CurrentUser, db: Db) -> dict[str, Any]:
    if user.is_guest:
        raise HTTPException(403, "Create a free account to use your own key.")
    if body.provider not in PROVIDERS:
        raise HTTPException(422, f"Provider must be one of: {', '.join(PROVIDERS)}.")
    try:
        value = {"provider": body.provider, "model": body.model.strip(), "api_key": body.api_key.strip()}
        user.llm_key_encrypted = fernet().encrypt(json.dumps(value).encode()).decode()
    except ConnectError as e:
        raise HTTPException(503, "Own keys are not set up on this server (no encryption key).") from e
    db.commit()
    return user_json(user)


@router.delete("/auth/llm-key")
def delete_llm_key(user: CurrentUser, db: Db) -> dict[str, Any]:
    user.llm_key_encrypted = None
    db.commit()
    return user_json(user)


def llm_for(user: User, default: LLMClient) -> LLMClient:
    """The user's own provider if they set one, else the server's model."""
    own = own_llm(user)
    if own is None:
        return default
    return OpenAICompatClient(PROVIDERS[own["provider"]], own["api_key"], own["model"])
