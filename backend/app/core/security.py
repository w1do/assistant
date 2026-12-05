"""Пароли, JWT access-токены и refresh-токены."""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta

import jwt
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher

from app.core.config import Settings, get_settings
from app.core.errors import UnauthenticatedError
from app.shared.time import utcnow

_BCRYPT_MAX_BYTES = 72
_password_hasher = PasswordHash((BcryptHasher(),))


def _truncate_password(password: str) -> str:
    """bcrypt ограничен 72 байтами: лишние символы отбрасываем стабильно и без ошибок."""
    encoded = password.encode("utf-8")
    if len(encoded) <= _BCRYPT_MAX_BYTES:
        return password
    return encoded[:_BCRYPT_MAX_BYTES].decode("utf-8", errors="ignore")


def hash_password(password: str) -> str:
    return _password_hasher.hash(_truncate_password(password))


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(_truncate_password(password), password_hash)
    except ValueError:
        return False


def create_access_token(user_id: uuid.UUID, settings: Settings | None = None) -> tuple[str, int]:
    """JWT access-токен и время его жизни в секундах."""
    config = settings or get_settings()
    expires_in = config.access_token_ttl_seconds
    now = utcnow()
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
        "type": "access",
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(
        payload,
        config.secret_key.get_secret_value(),
        algorithm=config.jwt_algorithm,
    )
    return token, expires_in


def decode_access_token(token: str, settings: Settings | None = None) -> uuid.UUID:
    """Проверяет access-токен и возвращает id пользователя."""
    config = settings or get_settings()
    try:
        payload = jwt.decode(
            token,
            config.secret_key.get_secret_value(),
            algorithms=[config.jwt_algorithm],
            options={"require": ["exp", "sub", "type"]},
        )
    except InvalidTokenError as exc:
        raise UnauthenticatedError("Токен недействителен или истёк") from exc
    if payload.get("type") != "access":
        raise UnauthenticatedError("Токен недействителен или истёк")
    try:
        return uuid.UUID(str(payload["sub"]))
    except (KeyError, ValueError) as exc:
        raise UnauthenticatedError("Токен недействителен или истёк") from exc


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    """В БД refresh-токен и токен приглашения лежат только хешем."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def refresh_token_ttl(remember: bool, settings: Settings | None = None) -> timedelta:
    config = settings or get_settings()
    days = config.refresh_token_ttl_days_remember if remember else config.refresh_token_ttl_days
    return timedelta(days=days)


def refresh_token_expires_at(remember: bool, settings: Settings | None = None) -> datetime:
    return utcnow() + refresh_token_ttl(remember, settings)
