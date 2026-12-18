import hashlib
import hmac
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import RateLimitBucket
from .errors import APIError
from .security import hmac_key


def enforce_limit(db: Session, *, action: str, key: str, maximum: int, window_seconds: int) -> None:
    now = datetime.now(timezone.utc)
    key_hash = hmac.new(hmac_key(), f"rate:{action}:{key}".encode("utf-8"), hashlib.sha256).hexdigest()
    expired = RateLimitBucket.window_started_at + timedelta(seconds=window_seconds) <= now
    stmt = insert(RateLimitBucket).values(
        action=action, key_hash=key_hash, window_started_at=now, window_seconds=window_seconds,
        count=1, blocked_until=None, updated_at=now,
    )
    stmt = stmt.on_conflict_do_update(
        constraint="uq_rate_limit_action_key",
        set_={
            "window_started_at": case((expired, now), else_=RateLimitBucket.window_started_at),
            "window_seconds": window_seconds,
            "count": case((expired, 1), else_=RateLimitBucket.count + 1),
            "blocked_until": case((expired, None), else_=RateLimitBucket.blocked_until),
            "updated_at": now,
        },
    ).returning(RateLimitBucket.count, RateLimitBucket.window_started_at, RateLimitBucket.blocked_until)
    count, window_start, blocked_until = db.execute(stmt).one()
    if count > maximum:
        retry = blocked_until or (window_start + timedelta(seconds=window_seconds))
        db.execute(
            update(RateLimitBucket)
            .where(RateLimitBucket.action == action, RateLimitBucket.key_hash == key_hash)
            .values(blocked_until=retry)
        )
        db.flush()
        db.commit()
        raise APIError("rate_limited", 429, retry_after=max(1, int((retry - now).total_seconds())))
    db.commit()


def enforce_auth_limits(db: Session, *, action: str, ip: str, email: str, ip_max: int, email_max: int, window_seconds: int) -> None:
    enforce_limit(db, action=f"{action}:ip", key=ip, maximum=ip_max, window_seconds=window_seconds)
    enforce_limit(db, action=f"{action}:account", key=email, maximum=email_max, window_seconds=window_seconds)
