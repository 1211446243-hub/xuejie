from __future__ import annotations

import base64
import hashlib
import re
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet

_hasher = PasswordHasher()
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SESSION_DAYS = 14
COOKIE_NAME = "xuejie_session"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def session_expiry() -> datetime:
    return utcnow() + timedelta(days=SESSION_DAYS)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_email(email: str) -> str | None:
    if not email or len(email) > 255 or not EMAIL_RE.match(email):
        return "邮箱格式不正确。"
    return None


def validate_password(password: str) -> str | None:
    if len(password) < 8:
        return "密码至少 8 位。"
    if len(password) > 128:
        return "密码过长，请控制在 128 位以内。"
    if not any(char.isalpha() for char in password) or not any(char.isdigit() for char in password):
        return "密码需同时包含字母和数字。"
    return None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _fernet(master: str) -> Fernet:
    digest = hashlib.sha256(master.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str, master: str) -> str:
    return _fernet(master).encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str, master: str) -> str:
    return _fernet(master).decrypt(token.encode("ascii")).decode("utf-8")


def secret_hint(value: str) -> str:
    tail = value[-4:] if len(value) >= 4 else "****"
    return f"已保存，末尾 {tail}"
