"""Доменные перечисления."""

from enum import StrEnum


class Role(StrEnum):
    """Роль в Workspace; `SUPER_ADMIN` — платформенный флаг пользователя."""

    SUPER_ADMIN = "super_admin"
    OWNER = "owner"
    ADMIN = "admin"
    EDITOR = "editor"


class AssistantTone(StrEnum):
    FRIENDLY = "friendly"
    FORMAL = "formal"
    NEUTRAL = "neutral"
    PLAYFUL = "playful"


class AssistantLanguage(StrEnum):
    RU = "ru"
    EN = "en"
    AUTO = "auto"


class WebhookStatus(StrEnum):
    NONE = "none"
    OK = "ok"
    ERROR = "error"


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    ERROR = "error"


class ScenarioStatus(StrEnum):
    """Статус сценария ответов: черновик не участвует в маршрутизации."""

    DRAFT = "draft"
    PUBLISHED = "published"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class BroadcastStatus(StrEnum):
    DRAFT = "draft"
    QUEUED = "queued"
    SENDING = "sending"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class BroadcastRecipientStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    BLOCKED = "blocked"


def enum_values(enum_cls: type[StrEnum]) -> list[str]:
    """Значения enum для хранения в БД (SQLAlchemy Enum по умолчанию пишет имена)."""
    return [member.value for member in enum_cls]


role_values = enum_values
