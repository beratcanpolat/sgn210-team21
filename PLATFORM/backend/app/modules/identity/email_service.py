import asyncio
import json
import logging
import os
import smtplib
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select

from app.db import SessionLocal
from app.models import EmailOutbox, EmailVerification, PasswordResetToken
from .privacy_content import DEVELOPMENT_NOTICES
from .security import outbox_key

logger = logging.getLogger("platform.email_outbox")
MAX_ATTEMPTS = 5
LEASE_SECONDS = 120

EMAIL_COPY = {
    "verify_email": {
        "en": ("Verify your email address", "Your 3D Printer Intelligence Platform verification code is: {code}\n\nIt expires in 15 minutes. If you did not request this, ignore this message."),
        "tr": ("E-posta adresinizi doğrulayın", "3D Printer Intelligence Platform doğrulama kodunuz: {code}\n\nKod 15 dakika içinde geçerliliğini yitirir. Bu isteği siz yapmadıysanız bu iletiyi yok sayın."),
    },
    "password_reset": {
        "en": ("Reset your password", "Your password reset code is: {code}\n\nIt expires in 30 minutes. If you did not request this, ignore this message."),
        "tr": ("Parolanızı sıfırlayın", "Parola sıfırlama kodunuz: {code}\n\nKod 30 dakika içinde geçerliliğini yitirir. Bu isteği siz yapmadıysanız bu iletiyi yok sayın."),
    },
}


def encrypt_payload(payload: dict) -> bytes:
    nonce = os.urandom(12)
    plain = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return nonce + AESGCM(outbox_key()).encrypt(nonce, plain, None)


def decrypt_payload(encrypted: bytes) -> dict:
    nonce, ciphertext = encrypted[:12], encrypted[12:]
    plain = AESGCM(outbox_key()).decrypt(nonce, ciphertext, None)
    return json.loads(plain.decode("utf-8"))


def queue_email(db, *, user_id: uuid.UUID, template_code: str, locale: str, payload: dict) -> EmailOutbox:
    row = EmailOutbox(
        user_id=user_id,
        template_code=template_code,
        locale=locale,
        payload_encrypted=encrypt_payload(payload),
        status="queued",
        attempt_count=0,
    )
    db.add(row)
    db.flush()
    return row


def _message(row_code: str, locale: str, payload: dict) -> EmailMessage:
    if row_code not in EMAIL_COPY or locale not in EMAIL_COPY[row_code]:
        raise ValueError("unsupported_email_template")
    subject, body = EMAIL_COPY[row_code][locale]
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = os.getenv("SMTP_FROM", "no-reply@printer-intelligence.local")
    message["To"] = payload["to"]
    message.set_content(body.format(code=payload["code"]))
    return message


def _is_challenge_current(db, payload: dict) -> bool:
    now = datetime.now(timezone.utc)
    challenge_id = uuid.UUID(payload["challenge_id"])
    if payload["kind"] == "verification":
        row = db.get(EmailVerification, challenge_id)
        return bool(row and row.is_active and row.expires_at > now)
    row = db.get(PasswordResetToken, challenge_id)
    return bool(row and row.is_active and row.expires_at > now)


def _send_smtp(message: EmailMessage) -> None:
    host = os.getenv("SMTP_HOST", "mailpit")
    port = int(os.getenv("SMTP_PORT", "1025"))
    timeout = float(os.getenv("SMTP_TIMEOUT_SECONDS", "5"))
    with smtplib.SMTP(host=host, port=port, timeout=timeout) as client:
        client.send_message(message)


def dispatch_one() -> bool:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        row = db.execute(
            select(EmailOutbox)
            .where(
                EmailOutbox.status.in_(["queued", "sending"]),
                EmailOutbox.available_at <= now,
                EmailOutbox.payload_encrypted.is_not(None),
            )
            .order_by(EmailOutbox.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        ).scalar_one_or_none()
        if row is None:
            return False
        row.status = "sending"
        row.attempt_count += 1
        row.available_at = now.replace(microsecond=0) + timedelta(seconds=LEASE_SECONDS)
        row_id, template_code, locale = row.id, row.template_code, row.locale
        encrypted = bytes(row.payload_encrypted)
        db.commit()

    try:
        payload = decrypt_payload(encrypted)
        with SessionLocal() as db:
            if not _is_challenge_current(db, payload):
                current = db.get(EmailOutbox, row_id)
                if current:
                    current.status = "failed"
                    current.last_error_code = "challenge_inactive"
                    current.payload_encrypted = None
                    db.commit()
                return True
        _send_smtp(_message(template_code, locale, payload))
        with SessionLocal() as db:
            current = db.get(EmailOutbox, row_id)
            if current:
                current.status = "sent"
                current.sent_at = datetime.now(timezone.utc)
                current.payload_encrypted = None
                current.last_error_code = None
                db.commit()
        return True
    except Exception:
        # Keep failure logs free of recipient, code, payload and provider details.
        with SessionLocal() as db:
            current = db.get(EmailOutbox, row_id)
            if current:
                current.last_error_code = "delivery_failed"
                if current.attempt_count >= MAX_ATTEMPTS:
                    current.status = "failed"
                    current.payload_encrypted = None
                else:
                    delays = (2, 10, 30, 60)
                    delay = delays[min(current.attempt_count - 1, len(delays) - 1)]
                    current.status = "queued"
                    current.available_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
                db.commit()
        logger.warning("Local email delivery failed; the outbox will retry or expire")
        return True


async def outbox_worker(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            worked = await asyncio.to_thread(dispatch_one)
        except Exception:
            logger.warning("Email outbox worker could not reach its database")
            worked = False
        if not worked:
            try:
                await asyncio.wait_for(stop.wait(), timeout=0.8)
            except asyncio.TimeoutError:
                pass


def development_notice(locale: str) -> str:
    return DEVELOPMENT_NOTICES[locale]
