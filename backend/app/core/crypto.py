"""Шифрование секретов (Fernet) и их маскирование."""

import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings, get_settings


def build_fernet(key: str) -> Fernet:
    """Строит Fernet из ключа; произвольная строка превращается в валидный ключ через sha256."""
    raw = key.encode("utf-8")
    try:
        return Fernet(raw)
    except (ValueError, TypeError):
        derived = base64.urlsafe_b64encode(hashlib.sha256(raw).digest())
        return Fernet(derived)


def mask_secret(value: str | None) -> str | None:
    """Маска секрета вида `sk-…abcd`; для коротких значений остаются только последние символы."""
    if not value:
        return None
    if len(value) <= 8:
        return "…" + value[-4:]
    return f"{value[:3]}…{value[-4:]}"


class SecretCipher:
    """Симметричное шифрование секретов Workspace (ключи LLM, токены ботов)."""

    def __init__(self, key: str) -> None:
        self._fernet = build_fernet(key)

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "SecretCipher":
        config = settings or get_settings()
        return cls(config.encryption_key.get_secret_value())

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            raise ValueError("Нечего шифровать: пустое значение")
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    def decrypt(self, token: str) -> str:
        return self._fernet.decrypt(token.encode("utf-8")).decode("utf-8")

    def decrypt_or_none(self, token: str | None) -> str | None:
        """Возвращает расшифрованное значение или None, если токен пуст/повреждён."""
        if not token:
            return None
        try:
            return self.decrypt(token)
        except InvalidToken:
            return None

    def masked(self, token: str | None) -> str | None:
        """Маска расшифрованного секрета для ответов API."""
        return mask_secret(self.decrypt_or_none(token))


@lru_cache
def get_cipher() -> SecretCipher:
    return SecretCipher.from_settings()
