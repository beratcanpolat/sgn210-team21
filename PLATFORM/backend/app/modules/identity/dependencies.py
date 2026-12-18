import hmac
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.db import get_db
from app.models import Role, Session, User, UserRole
from .errors import APIError
from .security import hash_session_token
from .support import request_ip

SESSION_COOKIE = "platform_session"
CSRF_COOKIE = "platform_csrf"
ABSOLUTE_SESSION_SECONDS = 60 * 60 * 24 * 14
IDLE_SESSION_SECONDS = 60 * 30


@dataclass
class AuthContext:
    user: User
    session: Session
    roles: set[str]


def get_auth_context(request: Request, db: DbSession = Depends(get_db)) -> AuthContext:
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        raise APIError("authentication_required", 401)
    row = db.execute(select(Session).where(Session.token_hash == hash_session_token(raw))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        raise APIError("authentication_required", 401)
    if row.last_seen_at and (now - row.last_seen_at).total_seconds() > IDLE_SESSION_SECONDS:
        row.revoked_at = now
        db.commit()
        raise APIError("authentication_required", 401)
    user = db.get(User, row.user_id)
    if user is None or user.status != "active" or user.email_verified_at is None or user.deleted_at is not None:
        raise APIError("account_unavailable", 403)
    if row.last_seen_at is None or (now - row.last_seen_at).total_seconds() >= 300:
        row.last_seen_at = now
        db.commit()
    role_codes = set(db.scalars(
        select(Role.code).join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user.id, UserRole.revoked_at.is_(None))
    ).all())
    request.state.locale = user.preferred_locale
    return AuthContext(user=user, session=row, roles=role_codes)


def require_csrf(request: Request, auth: AuthContext = Depends(get_auth_context)) -> AuthContext:
    origins = {value.strip().rstrip("/") for value in os.getenv("FRONTEND_ORIGINS", "http://localhost:3000").split(",") if value.strip()}
    origin = request.headers.get("origin", "").rstrip("/")
    if not origin or origin not in origins:
        raise APIError("origin_invalid", 403)
    cookie_value = request.cookies.get(CSRF_COOKIE, "")
    header_value = request.headers.get("x-csrf-token", "")
    if not cookie_value or not header_value or not hmac.compare_digest(cookie_value, header_value):
        raise APIError("csrf_invalid", 403)
    if not hmac.compare_digest(hash_session_token(header_value), auth.session.csrf_token_hash):
        raise APIError("csrf_invalid", 403)
    return auth


def require_roles(*allowed: str):
    def dependency(auth: AuthContext = Depends(get_auth_context)) -> AuthContext:
        if not auth.roles.intersection(allowed):
            raise APIError("access_denied", 403)
        return auth
    return dependency


def require_non_demo_account(auth: AuthContext = Depends(get_auth_context)) -> AuthContext:
    """Shared synthetic demo accounts must not expose personal account features."""
    if "teacher" in auth.roles:
        raise APIError("access_denied", 403)
    return auth


def create_session(db: DbSession, request: Request, user: User) -> tuple[Session, str, str]:
    now = datetime.now(timezone.utc)
    old_cookie = request.cookies.get(SESSION_COOKIE)
    if old_cookie:
        old = db.execute(select(Session).where(Session.token_hash == hash_session_token(old_cookie))).scalar_one_or_none()
        if old and old.revoked_at is None:
            old.revoked_at = now
    raw_session = __import__("secrets").token_urlsafe(32)
    raw_csrf = __import__("secrets").token_urlsafe(32)
    agent = request.headers.get("user-agent", "")[:512]
    ip = request_ip(request)
    try:
        import ipaddress
        address = ipaddress.ip_address(ip)
        ip_prefix = str(address.network_prefix if hasattr(address, "network_prefix") else address)
        if address.version == 4:
            ip_prefix = ".".join(ip.split(".")[:3]) + ".0/24"
        else:
            ip_prefix = ":".join(ip.split(":")[:4]) + "::/64"
    except ValueError:
        ip_prefix = None
    row = Session(
        user_id=user.id,
        token_hash=hash_session_token(raw_session),
        csrf_token_hash=hash_session_token(raw_csrf),
        created_at=now,
        expires_at=now + timedelta(seconds=ABSOLUTE_SESSION_SECONDS),
        last_seen_at=now,
        ip_prefix=ip_prefix,
        user_agent_hash=hash_session_token(agent) if agent else None,
    )
    db.add(row)
    db.flush()
    return row, raw_session, raw_csrf


def set_session_cookies(response, raw_session: str, raw_csrf: str) -> None:
    secure = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
    response.set_cookie(SESSION_COOKIE, raw_session, httponly=True, secure=secure, samesite="lax", path="/", max_age=ABSOLUTE_SESSION_SECONDS)
    response.set_cookie(CSRF_COOKIE, raw_csrf, httponly=False, secure=secure, samesite="strict", path="/", max_age=ABSOLUTE_SESSION_SECONDS)


def clear_session_cookies(response) -> None:
    secure = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
    response.delete_cookie(SESSION_COOKIE, path="/", secure=secure, httponly=True, samesite="lax")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=secure, httponly=False, samesite="strict")

