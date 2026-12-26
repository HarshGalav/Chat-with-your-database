"""The operator's view: usage, outcomes and slow queries. Only for ADMIN_EMAILS.

Counts only, plus the SQL of slow queries on the shared sample database. Nothing from users' own
databases is shown here: their SQL would reveal their schemas.
"""

from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Date, cast, func, select
from sqlalchemy.orm import Session as DbSession

from app.account import is_admin
from app.auth import current_user, get_db, utcnow
from app.models import Connection, DailyUsage, Feedback, QueryRun, User

router = APIRouter()


def admin_user(user: Annotated[User, Depends(current_user)]) -> User:
    if not is_admin(user):
        raise HTTPException(404, "Not found")  # don't advertise that the page exists
    return user


@router.get("/admin/stats")
def stats(_: Annotated[User, Depends(admin_user)], db: Annotated[DbSession, Depends(get_db)]) -> dict[str, Any]:
    now = utcnow()
    since_14d, since_7d = now - timedelta(days=14), now - timedelta(days=7)
    questions = dict(
        db.execute(
            select(DailyUsage.day, func.sum(DailyUsage.questions))
            .where(DailyUsage.day >= since_14d.date())
            .group_by(DailyUsage.day)
        ).all()
    )
    signups = dict(
        db.execute(
            select(cast(User.created_at, Date), func.count())
            .where(User.created_at >= since_14d, User.is_guest.is_(False))
            .group_by(cast(User.created_at, Date))
        ).all()
    )
    days = [(now - timedelta(days=i)).date() for i in range(13, -1, -1)]
    outcomes = db.execute(
        select(QueryRun.source, QueryRun.status, func.count())
        .where(QueryRun.created_at >= since_7d)
        .group_by(QueryRun.source, QueryRun.status)
    ).all()
    ratings = dict(
        db.execute(
            select(Feedback.rating, func.count())
            .where(Feedback.created_at >= now - timedelta(days=30))
            .group_by(Feedback.rating)
        ).all()
    )
    slowest = db.execute(
        select(QueryRun.sql, QueryRun.status, QueryRun.duration_ms, QueryRun.created_at)
        .join(Connection, Connection.id == QueryRun.connection_id)
        .where(Connection.kind == "sample", QueryRun.created_at >= since_7d, QueryRun.duration_ms.is_not(None))
        .order_by(QueryRun.duration_ms.desc())
        .limit(10)
    ).all()
    users = db.scalar(select(func.count()).select_from(User).where(User.is_guest.is_(False))) or 0
    guests = db.scalar(select(func.count()).select_from(User).where(User.is_guest)) or 0
    connected = db.scalar(select(func.count()).select_from(Connection).where(Connection.kind != "sample")) or 0
    return {
        "totals": {"users": users, "guests_now": guests, "connected_databases": connected},
        "days": [
            {"day": d.isoformat(), "questions": int(questions.get(d, 0)), "signups": signups.get(d, 0)} for d in days
        ],
        "outcomes_7d": [{"source": s, "status": st, "count": n} for s, st, n in outcomes],
        "ratings_30d": {"up": ratings.get(1, 0), "down": ratings.get(-1, 0)},
        "slowest_sample_queries_7d": [
            {"sql": sql, "status": st, "duration_ms": ms, "at": at.isoformat()} for sql, st, ms, at in slowest
        ],
    }
