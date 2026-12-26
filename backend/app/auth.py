"""Passwords, sessions, the current user and rate limits."""

import hashlib
import secrets
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app.config import settings
from app.models import Session, SessionLocal, User

COOKIE = "session"
USER_SESSION_DAYS = 7
GUEST_HOURS = 24

hasher = PasswordHasher()  # argon2id with the library's recommended parameters
# Verified against when the email is unknown, so a login takes the same time either way.
DUMMY_HASH = hasher.hash("not-a-real-password")


def utcnow() -> datetime:
    """Naive UTC, matching Postgres now() in the container (timestamp without time zone)."""
    return datetime.now(UTC).replace(tzinfo=None)


def get_db() -> Iterator[DbSession]:
    with SessionLocal() as db:
        yield db


def hash_password(password: str) -> str:
    return hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return hasher.verify(password_hash or DUMMY_HASH, password) and password_hash is not None
    except VerificationError:
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db: DbSession, user: User, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    lifetime = timedelta(hours=GUEST_HOURS) if user.is_guest else timedelta(days=USER_SESSION_DAYS)
    db.add(Session(token_hash=token_hash(token), user_id=user.id, expires_at=utcnow() + lifetime))
    db.execute(delete(Session).where(Session.expires_at < utcnow()))  # tidy up old sessions
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(lifetime.total_seconds()),
        httponly=True,  # not readable from JavaScript
        samesite="lax",  # not sent on cross-site POSTs
        secure=settings.cookie_secure,
        path="/",
    )


def end_session(db: DbSession, request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        db.execute(delete(Session).where(Session.token_hash == token_hash(token)))
        db.commit()
    response.delete_cookie(COOKIE, path="/")


def current_user(request: Request, db: DbSession = Depends(get_db)) -> User:  # noqa: B008
    token = request.cookies.get(COOKIE)
    if token:
        user = db.scalar(
            select(User)
            .join(Session, Session.user_id == User.id)
            .where(Session.token_hash == token_hash(token), Session.expires_at > utcnow())
        )
        if user:
            return user
    raise HTTPException(401, "Not signed in")


class RateLimiter:
    """Token bucket per key, in memory. Fine for one API process; several would need Redis."""

    def __init__(self) -> None:
        self.buckets: dict[str, tuple[float, float]] = {}  # key -> (tokens, last refill time)
        self.lock = threading.Lock()

    def allow(self, key: str, per_minute: int) -> bool:
        now = time.monotonic()
        with self.lock:
            tokens, last = self.buckets.get(key, (float(per_minute), now))
            tokens = min(float(per_minute), tokens + (now - last) * per_minute / 60)
            allowed = tokens >= 1
            self.buckets[key] = (tokens - 1 if allowed else tokens, now)
            return allowed

    def check(self, key: str, per_minute: int) -> None:
        if not self.allow(key, per_minute):
            raise HTTPException(429, "Too many requests. Please wait a minute and try again.")


limiter = RateLimiter()
