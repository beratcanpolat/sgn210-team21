import hashlib
import hmac
import os
import re
import secrets
from email_validator import EmailNotValidError, validate_email
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)
_DUMMY_HASH = password_hasher.hash("invalid-account-dummy-password-value")


def normalize_email(value: str) -> str:
    try:
        return validate_email(value.strip(), check_deliverability=False).normalized.casefold()
    except EmailNotValidError:
        raise ValueError("email_invalid") from None


def validate_password(value: str) -> str:
    if not 12 <= len(value) <= 128:
        raise ValueError("password_policy")
    if value.casefold() in {"password123!", "password1234", "qwerty123456", "letmein123456"} or len(set(value)) < 5:
        raise ValueError("password_policy")
    return value


def hash_password(value: str) -> str:
    return password_hasher.hash(validate_password(value))


def verify_password(encoded: str, supplied: str) -> bool:
    try:
        return password_hasher.verify(encoded, supplied)
    except (VerifyMismatchError, VerificationError, InvalidHashError, ValueError):
        return False


def dummy_verify(supplied: str) -> None:
    verify_password(_DUMMY_HASH, supplied)


def _secret_bytes(env_name: str) -> bytes:
    raw = os.environ.get(env_name, "")
    try:
        value = bytes.fromhex(raw)
    except ValueError:
        value = b""
    if len(value) != 32:
        raise RuntimeError(f"{env_name} must be a 32-byte hexadecimal secret")
    return value


def hmac_key() -> bytes:
    return _secret_bytes("AUTH_CODE_HMAC_KEY")


def outbox_key() -> bytes:
    return _secret_bytes("EMAIL_OUTBOX_ENCRYPTION_KEY")


def hash_one_time_code(purpose: str, user_id: str, code: str) -> str:
    message = f"{purpose}:{user_id}:{code}".encode("utf-8")
    return hmac.new(hmac_key(), message, hashlib.sha256).hexdigest()


def compare_code(purpose: str, user_id: str, supplied: str, stored_hash: str) -> bool:
    candidate = hash_one_time_code(purpose, user_id, supplied)
    return hmac.compare_digest(candidate, stored_hash)


def new_verification_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def new_reset_token() -> str:
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def email_fingerprint(email: str) -> str:
    return hmac.new(hmac_key(), f"audit-email:{email}".encode("utf-8"), hashlib.sha256).hexdigest()


def valid_code_shape(value: str) -> bool:
    return re.fullmatch(r"[0-9]{6}", value) is not None
