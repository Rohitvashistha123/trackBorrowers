"""Authentication primitives for password hashing and sessions."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta


PBKDF2_ROUNDS = 200_000
SESSION_TTL = timedelta(days=7)


def now_utc() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def iso_now() -> str:
    return now_utc().isoformat()


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    actual_salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        actual_salt,
        PBKDF2_ROUNDS,
    )
    return f"{actual_salt.hex()}:{digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    salt_hex, digest_hex = stored_hash.split(":", 1)
    candidate_hash = hash_password(password, salt=bytes.fromhex(salt_hex))
    return hmac.compare_digest(candidate_hash, stored_hash)


def new_session_values() -> tuple[str, str, str]:
    expires_at = now_utc() + SESSION_TTL
    return (
        secrets.token_urlsafe(32),
        secrets.token_urlsafe(24),
        expires_at.isoformat(),
    )

