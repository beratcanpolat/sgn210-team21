import hashlib
import hmac
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.db import get_db
from app.models import (
    EmailOutbox, EmailVerification, PasswordResetToken, PrivacyNotice,
    PrivacyRequest, Role, Session, User, UserNoticeRecord, UserRole,
)
from .dependencies import (
    AuthContext, CSRF_COOKIE, SESSION_COOKIE, clear_session_cookies,
    create_session, get_auth_context, require_csrf, require_non_demo_account, set_session_cookies,
)
from .email_service import queue_email
from .errors import APIError
from .rate_limit import enforce_auth_limits, enforce_limit
from .schemas import EmailCodeInput, EmailOnlyInput, LocaleInput, LoginInput, PasswordResetInput, PrivacyRequestInput, RegisterInput
from .security import (
    compare_code, email_fingerprint, hash_one_time_code, hash_password, hash_session_token,
    new_reset_token, new_verification_code, normalize_email, password_hasher,
    validate_password, verify_password, dummy_verify,
)
from .support import audit, fingerprint, request_ip, request_locale, require_public_request
from .privacy_content import (
    DEVELOPMENT_NOTICES,
    DEVELOPMENT_NOTICE_VERSION,
    PRIVACY_NOTICES_BY_VERSION,
)

router = APIRouter(prefix="/api/v1")
DEMO_ACCOUNT_EMAIL = "round1-demo@local.invalid"
VERIFICATION_TTL = timedelta(minutes=15)
VERIFICATION_COOLDOWN = timedelta(seconds=60)
RESET_TTL = timedelta(minutes=30)
MAX_CODE_ATTEMPTS = 5
SESSION_COOKIE_NAME = SESSION_COOKIE
CSRF_COOKIE_NAME = CSRF_COOKIE


def _verification_email(db: DbSession, request: Request, user: User, locale: str) -> None:
    active = db.execute(
        select(EmailVerification).where(EmailVerification.user_id == user.id, EmailVerification.is_active.is_(True)).with_for_update()
    ).scalar_one_or_none()
    if active:
        active.is_active = False
    now = datetime.now(timezone.utc)
    code = new_verification_code()
    challenge = EmailVerification(
        user_id=user.id,
        code_hash=hash_one_time_code("email-verification", str(user.id), code),
        is_active=True,
        expires_at=now + VERIFICATION_TTL,
        attempt_count=0,
        sent_at=now,
        resend_after=now + VERIFICATION_COOLDOWN,
    )
    db.add(challenge)
    db.flush()
    queue_email(
        db,
        user_id=user.id,
        template_code="verify_email",
        locale=locale,
        payload={"to": user.email_normalized, "code": code, "challenge_id": str(challenge.id), "kind": "verification"},
    )
    audit(db, request, actor_user_id=user.id, action="verification_issued", resource_type="email_verification", resource_id=challenge.id)


def _new_session_response(db: DbSession, request: Request, response: Response, user: User) -> Session:
    row, raw_session, raw_csrf = create_session(db, request, user)
    set_session_cookies(response, raw_session, raw_csrf)
    return row


def _user_payload(db: DbSession, user: User) -> dict:
    roles = db.scalars(
        select(Role.code).join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user.id, UserRole.revoked_at.is_(None))
    ).all()
    return {
        "id": str(user.id),
        "email": user.email_normalized,
        "full_name": user.display_name,
        "preferred_locale": user.preferred_locale,
        "status": user.status,
        "email_verified": user.email_verified_at is not None,
        "roles": roles,
    }


def _has_role(db: DbSession, user_id: uuid.UUID, role_code: str) -> bool:
    return db.execute(
        select(Role.code).join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id, UserRole.revoked_at.is_(None), Role.code == role_code)
    ).scalar_one_or_none() is not None


def _provision_demo_account(db: DbSession, request: Request) -> User:
    """Create the fixed demo identity once; its random password is never returned."""
    user = db.execute(
        select(User).where(User.email_normalized == DEMO_ACCOUNT_EMAIL).with_for_update()
    ).scalar_one_or_none()
    if user is not None:
        if user.status != "active" or user.email_verified_at is None or user.deleted_at is not None or not _has_role(db, user.id, "teacher"):
            raise APIError("service_unavailable", 503)
        return user

    teacher_role = db.execute(select(Role).where(Role.code == "teacher")).scalar_one_or_none()
    if teacher_role is None:
        raise APIError("service_unavailable", 503)
    now = datetime.now(timezone.utc)
    user = User(
        email_normalized=DEMO_ACCOUNT_EMAIL,
        password_hash=hash_password(secrets.token_urlsafe(48)),
        display_name="Round 1 Demo",
        preferred_locale="en",
        status="active",
        email_verified_at=now,
    )
    try:
        db.add(user)
        db.flush()
        db.add(UserRole(user_id=user.id, role_id=teacher_role.id, reason="restricted_demo_account"))
        db.flush()
        audit(db, request, actor_user_id=user.id, action="demo_account_provisioned", resource_type="user", resource_id=user.id)
    except IntegrityError:
        db.rollback()
        user = db.execute(
            select(User).where(User.email_normalized == DEMO_ACCOUNT_EMAIL).with_for_update()
        ).scalar_one_or_none()
        if user is None or user.status != "active" or user.email_verified_at is None or not _has_role(db, user.id, "teacher"):
            raise APIError("service_unavailable", 503) from None
    return user


def _queue_reset(db: DbSession, request: Request, user: User) -> None:
    db.execute(
        update(PasswordResetToken).where(PasswordResetToken.user_id == user.id, PasswordResetToken.is_active.is_(True))
        .values(is_active=False)
    )
    now = datetime.now(timezone.utc)
    raw = new_reset_token()
    token_hash = hash_session_token(raw)
    token = PasswordResetToken(user_id=user.id, token_hash=token_hash, is_active=True, expires_at=now + RESET_TTL, attempt_count=0)
    db.add(token)
    db.flush()
    queue_email(
        db,
        user_id=user.id,
        template_code="password_reset",
        locale=user.preferred_locale,
        payload={"to": user.email_normalized, "code": raw, "challenge_id": str(token.id), "kind": "password_reset"},
    )
    audit(db, request, actor_user_id=user.id, action="password_reset_requested", resource_type="user", resource_id=user.id)


@router.get("/privacy/notices/current")
def current_privacy_notice(locale: str = Query(default="en", pattern="^(en|tr)$"), db: DbSession = Depends(get_db)):
    notice = db.execute(
        select(PrivacyNotice)
        .where(
            PrivacyNotice.notice_type == "account",
            PrivacyNotice.locale == locale,
            PrivacyNotice.version.in_(tuple(PRIVACY_NOTICES_BY_VERSION.keys())),
            PrivacyNotice.published_at.is_not(None),
            PrivacyNotice.retired_at.is_(None),
        )
        .order_by(PrivacyNotice.published_at.desc(), PrivacyNotice.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if notice is None:
        raise APIError("service_unavailable", 503)
    content = PRIVACY_NOTICES_BY_VERSION[notice.version][locale]
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(digest, notice.content_sha256):
        raise APIError("service_unavailable", 503)
    return {"data": {"id": str(notice.id), "version": notice.version, "locale": notice.locale, "content": content, "content_sha256": notice.content_sha256}}


@router.post("/auth/register", status_code=202)
def register(body: RegisterInput, request: Request, db: DbSession = Depends(get_db)):
    require_public_request(request)
    locale = body.preferred_locale
    try:
        email = normalize_email(str(body.email))
        validate_password(body.password)
    except ValueError as exc:
        code = str(exc) if str(exc) in {"email_invalid", "password_policy"} else "request_invalid"
        raise APIError(code, 422) from None

    # Keep the reserved guest identity available only through the guarded demo flow.
    if email == DEMO_ACCOUNT_EMAIL:
        return {"data": {"message": "registration_received", "verification_required": True}}

    enforce_auth_limits(db, action="register", ip=request_ip(request), email=email, ip_max=20, email_max=3, window_seconds=3600)
    try:
        password_hash = hash_password(body.password)
    except ValueError:
        raise APIError("password_policy", 422) from None
    notice = db.execute(select(PrivacyNotice).where(
        PrivacyNotice.id == body.privacy_notice_id,
        PrivacyNotice.notice_type == "account",
        PrivacyNotice.locale == locale,
        PrivacyNotice.content_sha256 == body.privacy_notice_hash,
        PrivacyNotice.published_at.is_not(None),
        PrivacyNotice.retired_at.is_(None),
    )).scalar_one_or_none()
    if notice is None:
        raise APIError("privacy_notice_invalid", 409)

    try:
        user = db.execute(select(User).where(User.email_normalized == email).with_for_update()).scalar_one_or_none()
        if user is None:
            user = User(email_normalized=email, password_hash=password_hash, display_name=" ".join(body.full_name.split()), preferred_locale=locale, status="pending_email")
            db.add(user)
            db.flush()
            user_role = db.execute(select(Role).where(Role.code == "user")).scalar_one()
            db.add(UserRole(user_id=user.id, role_id=user_role.id, reason="self_registration"))
            now = datetime.now(timezone.utc)
            db.add(UserNoticeRecord(
                user_id=user.id, privacy_notice_id=notice.id, locale=locale,
                presented_at=now, acknowledged_at=now, channel="registration", notice_hash=notice.content_sha256,
            ))
            _verification_email(db, request, user, locale)
            audit(db, request, actor_user_id=user.id, action="account_registered", resource_type="user", resource_id=user.id)
        elif user.status == "pending_email":
            active = db.execute(select(EmailVerification).where(EmailVerification.user_id == user.id, EmailVerification.is_active.is_(True)).with_for_update()).scalar_one_or_none()
            if active is None or active.resend_after <= datetime.now(timezone.utc) or active.expires_at <= datetime.now(timezone.utc):
                _verification_email(db, request, user, user.preferred_locale)
        db.commit()
    except IntegrityError:
        db.rollback()
        # Concurrent registrations for one normalized address receive the same public response.
    return {"data": {"message": "registration_received", "verification_required": True}}


@router.post("/auth/email-verification/confirm")
def confirm_email(body: EmailCodeInput, request: Request, response: Response, db: DbSession = Depends(get_db)):
    require_public_request(request)
    email = normalize_email(str(body.email))
    enforce_auth_limits(db, action="verify", ip=request_ip(request), email=email, ip_max=30, email_max=12, window_seconds=900)
    now = datetime.now(timezone.utc)
    result = "invalid"
    with db.begin():
        user = db.execute(select(User).where(User.email_normalized == email).with_for_update()).scalar_one_or_none()
        challenge = None
        if user is not None and user.status == "pending_email":
            challenge = db.execute(select(EmailVerification).where(
                EmailVerification.user_id == user.id, EmailVerification.is_active.is_(True)
            ).with_for_update()).scalar_one_or_none()
        if challenge:
            if challenge.expires_at <= now or challenge.attempt_count >= MAX_CODE_ATTEMPTS:
                challenge.is_active = False
            elif compare_code("email-verification", str(user.id), body.code, challenge.code_hash):
                challenge.is_active = False
                challenge.consumed_at = now
                user.status = "active"
                user.email_verified_at = now
                user.last_login_at = now
                _new_session_response(db, request, response, user)
                audit(db, request, actor_user_id=user.id, action="email_verified", resource_type="user", resource_id=user.id)
                result = "verified"
            else:
                challenge.attempt_count += 1
                if challenge.attempt_count >= MAX_CODE_ATTEMPTS:
                    challenge.is_active = False
                audit(db, request, actor_user_id=user.id, action="verification_failed", resource_type="email_verification", resource_id=challenge.id, outcome="denied")
        if result != "verified":
            audit(db, request, actor_user_id=user.id if user else None, action="email_verification_attempt", resource_type="user", resource_id=user.id if user else None, outcome="denied", metadata={"email_fingerprint": fingerprint(email)})
    if result != "verified":
        raise APIError("verification_invalid", 400)
    db.commit()
    return {"data": {"message": "verification_complete", "user": _user_payload(db, user)}}


@router.post("/auth/email-verification/resend", status_code=202)
def resend_verification(body: EmailOnlyInput, request: Request, db: DbSession = Depends(get_db)):
    require_public_request(request)
    email = normalize_email(str(body.email))
    enforce_auth_limits(db, action="verification-resend", ip=request_ip(request), email=email, ip_max=20, email_max=5, window_seconds=3600)
    user = db.execute(select(User).where(User.email_normalized == email).with_for_update()).scalar_one_or_none()
    if user and user.status == "pending_email":
        active = db.execute(select(EmailVerification).where(EmailVerification.user_id == user.id, EmailVerification.is_active.is_(True)).with_for_update()).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if active is None or active.resend_after <= now or active.expires_at <= now:
            _verification_email(db, request, user, user.preferred_locale)
            db.commit()
    return {"data": {"message": "verification_resent"}}


@router.post("/auth/login")
def login(body: LoginInput, request: Request, response: Response, db: DbSession = Depends(get_db)):
    require_public_request(request)
    email = normalize_email(str(body.email))
    enforce_auth_limits(db, action="login", ip=request_ip(request), email=email, ip_max=20, email_max=10, window_seconds=900)
    user = db.execute(select(User).where(User.email_normalized == email).with_for_update()).scalar_one_or_none()
    if user is None:
        dummy_verify(body.password)
        valid = False
    else:
        valid = verify_password(user.password_hash, body.password)
    if user is None or not valid:
        audit(db, request, actor_user_id=None, action="login_failed", resource_type="user", outcome="denied", metadata={"email_fingerprint": email_fingerprint(email)})
        db.commit()
        raise APIError("login_invalid", 401)
    if user.status == "pending_email" or user.email_verified_at is None:
        audit(db, request, actor_user_id=user.id, action="login_unverified", resource_type="user", resource_id=user.id, outcome="denied")
        db.commit()
        raise APIError("email_unverified", 403)
    if user.status != "active" or user.deleted_at is not None:
        audit(db, request, actor_user_id=user.id, action="login_blocked", resource_type="user", resource_id=user.id, outcome="denied")
        db.commit()
        raise APIError("account_unavailable", 403)
    if password_hasher.check_needs_rehash(user.password_hash):
        user.password_hash = password_hasher.hash(body.password)
    user.last_login_at = datetime.now(timezone.utc)
    _new_session_response(db, request, response, user)
    audit(db, request, actor_user_id=user.id, action="login_succeeded", resource_type="user", resource_id=user.id)
    db.commit()
    return {"data": {"user": _user_payload(db, user)}}


@router.post("/auth/demo-login")
def demo_login(request: Request, response: Response, db: DbSession = Depends(get_db)):
    require_public_request(request)
    if os.getenv("DEMO_LOGIN_ENABLED", "false").lower() != "true":
        raise APIError("service_unavailable", 503)
    enforce_auth_limits(
        db, action="demo-login", ip=request_ip(request), email=DEMO_ACCOUNT_EMAIL,
        ip_max=10, email_max=100, window_seconds=900,
    )
    user = _provision_demo_account(db, request)
    user.last_login_at = datetime.now(timezone.utc)
    _new_session_response(db, request, response, user)
    audit(db, request, actor_user_id=user.id, action="demo_login_succeeded", resource_type="user", resource_id=user.id)
    db.commit()
    return {"data": {"user": _user_payload(db, user)}}


@router.get("/auth/session")
def current_session(auth: AuthContext = Depends(get_auth_context), db: DbSession = Depends(get_db)):
    return {"data": {"user": _user_payload(db, auth.user), "session": {"id": str(auth.session.id), "expires_at": auth.session.expires_at.isoformat()}}}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: DbSession = Depends(get_db), auth: AuthContext = Depends(require_csrf)):
    auth.session.revoked_at = datetime.now(timezone.utc)
    audit(db, request, actor_user_id=auth.user.id, action="logout", resource_type="session", resource_id=auth.session.id)
    db.commit()
    clear_session_cookies(response)
    return {"data": {"message": "logout_complete"}}


@router.post("/auth/logout-all")
def logout_all(request: Request, response: Response, db: DbSession = Depends(get_db), auth: AuthContext = Depends(require_csrf)):
    if "teacher" in auth.roles:
        raise APIError("access_denied", 403)
    now = datetime.now(timezone.utc)
    db.execute(update(Session).where(Session.user_id == auth.user.id, Session.revoked_at.is_(None)).values(revoked_at=now))
    audit(db, request, actor_user_id=auth.user.id, action="logout_all", resource_type="user", resource_id=auth.user.id)
    db.commit()
    clear_session_cookies(response)
    return {"data": {"message": "sessions_revoked"}}


@router.post("/auth/password-reset/request", status_code=202)
def password_reset_request(body: EmailOnlyInput, request: Request, db: DbSession = Depends(get_db)):
    require_public_request(request)
    email = normalize_email(str(body.email))
    enforce_auth_limits(db, action="password-reset-request", ip=request_ip(request), email=email, ip_max=20, email_max=3, window_seconds=3600)
    user = db.execute(select(User).where(User.email_normalized == email).with_for_update()).scalar_one_or_none()
    if user and user.status == "active" and user.deleted_at is None and user.email_verified_at is not None and not _has_role(db, user.id, "teacher"):
        _queue_reset(db, request, user)
        db.commit()
    return {"data": {"message": "password_reset_received"}}


@router.post("/auth/password-reset/confirm")
def password_reset_confirm(body: PasswordResetInput, request: Request, db: DbSession = Depends(get_db)):
    require_public_request(request)
    email = normalize_email(str(body.email))
    enforce_auth_limits(db, action="password-reset-confirm", ip=request_ip(request), email=email, ip_max=30, email_max=10, window_seconds=900)
    try:
        new_hash = hash_password(body.new_password)
    except ValueError:
        raise APIError("password_policy", 422) from None
    token_hash = hash_session_token(body.reset_code)
    now = datetime.now(timezone.utc)
    result = "invalid"
    with db.begin():
        user = db.execute(select(User).where(User.email_normalized == email).with_for_update()).scalar_one_or_none()
        if user is not None and _has_role(db, user.id, "teacher"):
            user = None
        token = None
        if user and user.status == "active" and user.deleted_at is None:
            token = db.execute(select(PasswordResetToken).where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.token_hash == token_hash,
                PasswordResetToken.is_active.is_(True),
            ).with_for_update()).scalar_one_or_none()
            if token is None:
                active_token = db.execute(select(PasswordResetToken).where(
                    PasswordResetToken.user_id == user.id,
                    PasswordResetToken.is_active.is_(True),
                ).with_for_update()).scalar_one_or_none()
                if active_token:
                    active_token.attempt_count += 1
                    if active_token.attempt_count >= MAX_CODE_ATTEMPTS:
                        active_token.is_active = False
        if token:
            if token.expires_at <= now or token.attempt_count >= MAX_CODE_ATTEMPTS:
                token.is_active = False
            else:
                token.consumed_at = now
                token.is_active = False
                user.password_hash = new_hash
                db.execute(update(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None)).values(revoked_at=now))
                audit(db, request, actor_user_id=user.id, action="password_reset_completed", resource_type="user", resource_id=user.id)
                result = "reset"
        if result != "reset":
            audit(db, request, actor_user_id=user.id if user else None, action="password_reset_failed", resource_type="user", resource_id=user.id if user else None, outcome="denied", metadata={"email_fingerprint": fingerprint(email)})
    if result != "reset":
        raise APIError("password_reset_invalid", 400)
    db.commit()
    return {"data": {"message": "password_reset_complete"}}


@router.get("/users/me")
def get_profile(auth: AuthContext = Depends(require_non_demo_account), db: DbSession = Depends(get_db)):
    return {"data": {"user": _user_payload(db, auth.user)}}


@router.patch("/users/me/language")
def update_language(body: LocaleInput, request: Request, db: DbSession = Depends(get_db), auth: AuthContext = Depends(require_csrf)):
    if "teacher" in auth.roles:
        raise APIError("access_denied", 403)
    auth.user.preferred_locale = body.preferred_locale
    audit(db, request, actor_user_id=auth.user.id, action="language_preference_changed", resource_type="user", resource_id=auth.user.id, metadata={"locale": body.preferred_locale})
    db.commit()
    return {"data": {"user": _user_payload(db, auth.user)}}


@router.get("/users/me/sessions")
def list_sessions(auth: AuthContext = Depends(require_non_demo_account), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(Session).where(Session.user_id == auth.user.id, Session.revoked_at.is_(None), Session.expires_at > datetime.now(timezone.utc)).order_by(Session.created_at.desc())).all()
    return {"data": {"sessions": [{
        "id": str(row.id), "created_at": row.created_at.isoformat(),
        "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
        "expires_at": row.expires_at.isoformat(), "ip_prefix": row.ip_prefix,
        "current": row.id == auth.session.id,
    } for row in rows]}}


@router.delete("/users/me/sessions/{session_id}")
def revoke_session(session_id: uuid.UUID, request: Request, response: Response, db: DbSession = Depends(get_db), auth: AuthContext = Depends(require_csrf)):
    if "teacher" in auth.roles:
        raise APIError("access_denied", 403)
    row = db.execute(select(Session).where(Session.id == session_id, Session.user_id == auth.user.id, Session.revoked_at.is_(None)).with_for_update()).scalar_one_or_none()
    if row is None:
        raise APIError("resource_not_found", 404)
    row.revoked_at = datetime.now(timezone.utc)
    audit(db, request, actor_user_id=auth.user.id, action="session_revoked", resource_type="session", resource_id=row.id)
    current = row.id == auth.session.id
    db.commit()
    if current:
        clear_session_cookies(response)
    return {"data": {"revoked": True, "current": current}}


@router.post("/users/me/privacy-requests", status_code=201)
def create_privacy_request(body: PrivacyRequestInput, request: Request, db: DbSession = Depends(get_db), auth: AuthContext = Depends(require_csrf)):
    if "teacher" in auth.roles:
        raise APIError("access_denied", 403)
    row = PrivacyRequest(user_id=auth.user.id, request_type=body.request_type, status="received")
    db.add(row)
    db.flush()
    audit(db, request, actor_user_id=auth.user.id, action="privacy_request_created", resource_type="privacy_request", resource_id=row.id)
    db.commit()
    return {"data": {"id": str(row.id), "request_type": row.request_type, "status": row.status, "requested_at": row.requested_at.isoformat()}}


@router.get("/users/me/privacy-requests")
def list_privacy_requests(auth: AuthContext = Depends(require_non_demo_account), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(PrivacyRequest).where(PrivacyRequest.user_id == auth.user.id).order_by(PrivacyRequest.requested_at.desc())).all()
    return {"data": {"requests": [{"id": str(row.id), "request_type": row.request_type, "status": row.status, "requested_at": row.requested_at.isoformat(), "completed_at": row.completed_at.isoformat() if row.completed_at else None} for row in rows]}}


