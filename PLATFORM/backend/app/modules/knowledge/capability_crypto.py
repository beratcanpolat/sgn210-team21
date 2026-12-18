"""Local HMAC primitives for privileged knowledge-operation capabilities.

This module only loads and uses the signing key. It does not authorize actions,
construct capabilities, or contact the database.
"""
import base64
import binascii
import hashlib
import hmac
import json
import os
import re
from pathlib import Path
from typing import Any


_VERSION = re.compile(r"capability-v[1-9][0-9]*\Z")
_ALGORITHM = "HMAC-SHA-256"
_KEY_ENV = "CAPABILITY_SECRET_FILE"


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def load_capability_key() -> tuple[str, bytes]:
    """Load a versioned 32-byte key exclusively from CAPABILITY_SECRET_FILE."""
    path_value = os.environ.get(_KEY_ENV)
    if not path_value:
        raise RuntimeError("CAPABILITY_SECRET_FILE is required")
    try:
        raw = Path(path_value).read_bytes()
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)
        if not isinstance(data, dict) or set(data) != {"key_version", "algorithm", "key_base64"}:
            raise ValueError("invalid secret structure")
        version = data["key_version"]
        if not isinstance(version, str) or not _VERSION.fullmatch(version):
            raise ValueError("invalid key version")
        if data["algorithm"] != _ALGORITHM:
            raise ValueError("unsupported algorithm")
        encoded = data["key_base64"]
        if not isinstance(encoded, str):
            raise ValueError("invalid key encoding")
        key = base64.b64decode(encoded, validate=True)
        if len(key) != 32:
            raise ValueError("invalid key length")
        return version, key
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, binascii.Error) as exc:
        # Keep paths, parser details, and secret material out of public errors/logs.
        raise RuntimeError("Capability signing secret is unavailable or invalid") from None


def sign_capability(message: bytes) -> tuple[str, str]:
    """Return (key version, lowercase hex HMAC-SHA-256 signature)."""
    version, key = load_capability_key()
    return version, hmac.new(key, message, hashlib.sha256).hexdigest()


def verify_capability_signature(message: bytes, signature_hex: str, key_version: str) -> bool:
    """Verify a hex signature in constant time; malformed inputs fail closed."""
    if not isinstance(message, bytes) or not isinstance(signature_hex, str):
        return False
    if not re.fullmatch(r"[0-9a-fA-F]{64}", signature_hex):
        return False
    try:
        active_version, key = load_capability_key()
    except RuntimeError:
        return False
    if not hmac.compare_digest(active_version.encode("ascii"), str(key_version).encode("ascii", "ignore")):
        return False
    expected = hmac.new(key, message, hashlib.sha256).digest()
    try:
        supplied = bytes.fromhex(signature_hex)
    except ValueError:
        return False
    return hmac.compare_digest(expected, supplied)
